import { describe, expect, it, vi } from 'vitest';
import type { ImageFileResponse } from '@xiehe/api-contracts/generated';
import { ApiClientError } from '@xiehe/api-client';
import {
  createAnnotationDocument,
  decodeAnnotationDocument,
  type AnnotationDocument,
} from '@xiehe/imaging-core/annotation-document';
import {
  createEmptyBindings,
  createManualPointRef,
} from '@xiehe/imaging-core/bindings';
import {
  AnnotationSource,
  type MeasurementData,
  type Point,
} from '@xiehe/imaging-core/contracts';
import { ImageEditorSession } from './ImageEditorSession';
import { EditorReadoutStore } from './EditorReadoutStore';
import type { ImageEditorGateway } from './ports';
import { imageToScreen } from '@xiehe/imaging-core/canvas';
import { CanvasInteraction } from '@/features/image-editor/components/interaction/CanvasInteraction';

function image(
  annotation: AnnotationDocument | null,
  overrides: Partial<ImageFileResponse> = {}
): ImageFileResponse {
  return {
    id: 42,
    annotation: annotation as unknown as ImageFileResponse['annotation'],
    annotation_version: 7,
    created_at: '2026-10-21T00:00:00Z',
    description: '正位X光片',
    file_type: 'PNG',
    file_uuid: 'test-image',
    file_size: 100,
    has_annotation: !!annotation,
    mime_type: 'image/png',
    object_key: 'test.png',
    original_filename: 'test.png',
    patient_id: null,
    status: 'PROCESSED',
    storage_bucket: 'test',
    storage_etag: null,
    study_date: null,
    thumbnail_path: null,
    upload_progress: 100,
    uploaded_at: null,
    uploaded_by: 1,
    ...overrides,
  };
}
const points = [
  { x: 100, y: 100 },
  { x: 300, y: 120 },
  { x: 120, y: 300 },
  { x: 320, y: 320 },
  { x: 100, y: 600 },
  { x: 300, y: 620 },
  { x: 150, y: 800 },
  { x: 350, y: 820 },
  { x: 200, y: 1000 },
  { x: 400, y: 1020 },
];
function document(measurements: MeasurementData[] = []) {
  return createAnnotationDocument({
    measurements,
    imageWidth: 1000,
    imageHeight: 2000,
    standardDistance: 100,
    standardDistancePoints: [
      { x: 100, y: 1800 },
      { x: 300, y: 1800 },
    ],
    pointBindings: createEmptyBindings(),
    reportText: '已有报告',
    savedAt: '2026-10-20T00:00:00Z',
  });
}
async function setup(source = image(document()), thumbnail = false) {
  const gateway = {
    measure: vi
      .fn<ImageEditorGateway['measure']>()
      .mockResolvedValue({ measurements: [] }),
    generate: vi
      .fn<ImageEditorGateway['generate']>()
      .mockResolvedValue({ report: '生成报告' }),
    getImage: vi.fn<ImageEditorGateway['getImage']>().mockResolvedValue(source),
    getPreview: vi
      .fn<ImageEditorGateway['getPreview']>()
      .mockResolvedValue({ uri: 'test://image', isThumbnail: thumbnail }),
    save: vi
      .fn<ImageEditorGateway['save']>()
      .mockResolvedValue({ annotation_version: 8 }),
  };
  const session = new ImageEditorSession(42, gateway);
  await session.load();
  session.imageLoaded({
    width: thumbnail ? 200 : 1000,
    height: thumbnail ? 400 : 2000,
  });
  return { session, gateway };
}
function draw(session: ImageEditorSession, type: string, supplied: Point[]) {
  session.chooseTool(type);
  supplied.forEach(point => session.placePoint(point, 1));
}

describe('mobile image editing workflow', () => {
  it.each([false, true])(
    'reopens saved AI Cobb and keeps both drag directions synchronized (legacy flag=%s)',
    async legacy => {
      const { session, gateway } = await setup();
      gateway.measure.mockResolvedValue({
        measurements: [
          {
            type: 'Cobb-Auto1',
            value: '10.00°',
            points: points.slice(0, 4),
            upper_vertebra: 'T1',
            lower_vertebra: 'T3',
          },
        ],
        vertebrae: ['T1-1', 'T1-2', 'T3-3', 'T3-4'].map((label, index) => ({
          label,
          corners: [points[index], points[index], points[index], points[index]],
          confidence: 0.9,
          source: AnnotationSource.AI,
        })),
      });
      expect(await session.analyze()).toBe(true);
      const id = session.snapshot!.measurements[0].id;
      expect(session.snapshot!.measurements[0].keypointSynced).toBe(true);
      expect(await session.save()).toBe(true);
      const saved = gateway.save.mock.calls[0][0].annotation;
      const wire = JSON.parse(JSON.stringify(saved));
      if (legacy) wire.measurements[0].keypointSynced = 1;
      const reopened = await setup(image(wire));
      const next = reopened.session;
      expect(next.snapshot!.measurements[0].keypointSynced).toBe(true);
      const fromKeypoint = { x: 80, y: 90 };
      next.beginDrag({ kind: 'keypoint', keypointId: 'T1-1' });
      next.moveDrag(fromKeypoint);
      next.endDrag();
      expect(next.snapshot!.measurements[0].points[0]).toEqual(fromKeypoint);
      const fromCobb = { x: 340, y: 350 };
      next.beginDrag({ kind: 'point', measurementId: id, pointIndex: 3 });
      next.moveDrag(fromCobb);
      next.endDrag();
      expect(
        next.snapshot!.keypoints.find(k => k.id === 'T3-4')?.point
      ).toEqual(fromCobb);
      next.undo();
      expect(
        next.snapshot!.keypoints.find(k => k.id === 'T3-4')?.point
      ).toEqual(points[3]);
      next.redo();
      expect(await next.save()).toBe(true);
      const again = reopened.gateway.save.mock.calls[0][0].annotation;
      expect(again.measurements[0]).toMatchObject({
        id,
        keypointSynced: true,
        points: [fromKeypoint, points[1], points[2], fromCobb],
      });
    }
  );

  it('throttles readouts during a drag but immediately publishes the final or cancelled state', async () => {
    const { session } = await setup(
      image(
        document([
          {
            id: 'line',
            type: 'aux-length',
            value: '100mm',
            points: points.slice(0, 2),
          },
        ])
      )
    );
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] });
    try {
      const readouts = new EditorReadoutStore(session);
      const listener = vi.fn();
      const unsubscribe = readouts.subscribe(listener);
      session.beginDrag({
        kind: 'point',
        measurementId: 'line',
        pointIndex: 0,
      });
      expect(readouts.getState().dragging).toBe(true);
      listener.mockClear();
      const before = readouts.getState();
      for (let x = 110; x <= 200; x++) session.moveDrag({ x, y: 150 });
      expect(readouts.getState()).toBe(before);
      expect(listener).not.toHaveBeenCalled();
      vi.advanceTimersByTime(100);
      expect(listener).toHaveBeenCalledOnce();
      expect(readouts.getState().history?.present).toBe(session.snapshot);
      session.moveDrag({ x: 250, y: 200 });
      session.endDrag();
      expect(readouts.getState().history?.present).toBe(session.snapshot);
      expect(readouts.getState().dragging).toBe(false);
      const committed = readouts.getState();
      vi.advanceTimersByTime(200);
      expect(readouts.getState()).toBe(committed);
      session.beginDrag({
        kind: 'point',
        measurementId: 'line',
        pointIndex: 0,
      });
      session.moveDrag({ x: 999, y: 999 });
      session.cancelDrag();
      const cancelled = readouts.getState();
      expect(cancelled.history?.present.measurements[0].points[0]).toEqual({
        x: 250,
        y: 200,
      });
      vi.advanceTimersByTime(200);
      expect(readouts.getState()).toBe(cancelled);
      unsubscribe();
    } finally {
      vi.useRealTimers();
    }
  });

  it('releases pending readout timers when the last view unsubscribes and reconnects to fresh state', async () => {
    const { session } = await setup(
      image(
        document([
          {
            id: 'line',
            type: 'aux-length',
            value: '',
            points: points.slice(0, 2),
          },
        ])
      )
    );
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] });
    try {
      const readouts = new EditorReadoutStore(session),
        first = vi.fn(),
        second = vi.fn();
      const unsubscribeFirst = readouts.subscribe(first),
        unsubscribeSecond = readouts.subscribe(second);
      session.beginDrag({
        kind: 'point',
        measurementId: 'line',
        pointIndex: 0,
      });
      session.moveDrag({ x: 200, y: 300 });
      first.mockClear();
      second.mockClear();
      unsubscribeFirst();
      vi.advanceTimersByTime(100);
      expect(first).not.toHaveBeenCalled();
      expect(second).toHaveBeenCalledOnce();
      session.moveDrag({ x: 250, y: 350 });
      unsubscribeSecond();
      expect(vi.getTimerCount()).toBe(0);
      session.endDrag();
      const detach = readouts.subscribe(first);
      expect(readouts.getState()).toBe(session.getState());
      detach();
    } finally {
      vi.useRealTimers();
    }
  });
  it('isolates preview subscribers, keeps the immutable baseline and flushes the final gesture coordinate', async () => {
    const { session, gateway } = await setup(
      image(
        document([
          {
            id: 'line',
            type: 'aux-length',
            value: '100mm',
            points: points.slice(0, 2),
          },
          {
            id: 'other',
            type: 'aux-length',
            value: '旧值',
            points: points.slice(4, 6),
          },
        ])
      )
    );
    const before = session.snapshot!;
    const freeze = (value: object) => {
      Object.values(value).forEach(child => {
        if (child && typeof child === 'object') freeze(child);
      });
      Object.freeze(value);
    };
    freeze(before);
    const interaction = new CanvasInteraction(session);
    const context = {
      imageScale: 2,
      imagePosition: { x: 40, y: 80 },
      imageNaturalSize: { width: 1000, height: 2000 },
      containerSize: { width: 400, height: 800 },
    };
    const start = imageToScreen(points[0], context);
    const plan = interaction.begin(1, start, context);
    expect(plan.kind).toBe('annotation');
    const screenState = session.getScreenState();
    const screenListener = vi.fn(),
      previewListener = vi.fn();
    session.subscribeScreen(screenListener);
    session.subscribe(previewListener);
    interaction.move(1, {
      ...start,
      x: start.x + 8,
      translationX: 8,
      translationY: 0,
    });
    expect(session.getScreenState()).toBe(screenState);
    expect(screenListener).not.toHaveBeenCalled();
    expect(previewListener).toHaveBeenCalledOnce();
    interaction.move(1, {
      ...start,
      x: start.x + 8,
      translationX: 8,
      translationY: 0,
    });
    expect(previewListener).toHaveBeenCalledOnce();
    expect(session.snapshot?.measurements[1]).toBe(before.measurements[1]);
    expect(before.measurements[0].points[0]).toEqual(points[0]);
    interaction.end(1, {
      ...start,
      x: start.x + 16,
      translationX: 16,
      translationY: 0,
    });
    expect(session.snapshot?.measurements[0].points[0]).toEqual({
      x: 120,
      y: 100,
    });
    expect(session.getState().history?.past).toHaveLength(1);
    expect(session.getScreenState().dragging).toBe(false);
    const ended = session.snapshot;
    interaction.move(1, {
      ...start,
      x: 999,
      translationX: 999,
      translationY: 0,
    });
    expect(session.snapshot).toBe(ended);
    expect(gateway.save).not.toHaveBeenCalled();
    session.undo();
    expect(session.snapshot).toEqual(before);
    session.redo();
    expect(session.snapshot).toEqual(ended);
    await session.save();
    expect(
      gateway.save.mock.calls[0][0].annotation.measurements?.[0].points[0]
    ).toEqual({ x: 120, y: 100 });
  });

  it('cancels an interrupted gesture and ignores its late frames after the next gesture or disposal', async () => {
    const { session } = await setup(
      image(
        document([
          {
            id: 'line',
            type: 'aux-length',
            value: '',
            points: points.slice(0, 2),
          },
        ])
      )
    );
    const before = structuredClone(session.snapshot);
    const interaction = new CanvasInteraction(session);
    const context = {
      imageScale: 1,
      imagePosition: { x: 0, y: 0 },
      imageNaturalSize: { width: 1000, height: 2000 },
      containerSize: { width: 1000, height: 2000 },
    };
    const sample = { ...points[0], translationX: 0, translationY: 0 };
    interaction.begin(1, sample, context);
    interaction.move(1, { ...sample, x: 180 });
    interaction.cancel(1);
    interaction.end(1, { ...sample, x: 190 });
    expect(session.snapshot).toEqual(before);
    expect(session.getState().history?.past).toHaveLength(0);
    interaction.begin(2, sample, context);
    interaction.move(2, { ...sample, x: 160 });
    const current = session.snapshot;
    interaction.cancel(1);
    interaction.move(1, { ...sample, x: 999 });
    expect(session.snapshot).toBe(current);
    interaction.dispose();
    interaction.move(2, { ...sample, x: 999 });
    interaction.end(2, { ...sample, x: 999 });
    expect(session.snapshot).toEqual(before);
  });

  it('pans from empty space along the extension of a TS guide after zoom and pan', async () => {
    const ts: MeasurementData = {
      id: 'ts',
      type: 'ts',
      value: '',
      points: [
        { x: 450, y: 500 },
        { x: 550, y: 500 },
        { x: 450, y: 560 },
        { x: 550, y: 560 },
        { x: 630, y: 1400 },
        { x: 730, y: 1400 },
      ],
    };
    const { session } = await setup(image(document([ts])));
    const interaction = new CanvasInteraction(session);
    const context = {
      imageScale: 2,
      imagePosition: { x: 35, y: 90 },
      imageNaturalSize: { width: 1000, height: 2000 },
      containerSize: { width: 400, height: 800 },
    };
    const beginAt = (id: number, point: Point) => {
      const screen = imageToScreen(point, context);
      return interaction.begin(id, screen, context);
    };
    const before = session.snapshot;
    expect(beginAt(1, { x: 500, y: 1000 }).kind).toBe('viewport');
    expect(session.getState().selection).toBeNull();
    expect(session.snapshot).toBe(before);
    // 同一条竖线靠近 C7 的可见部分仍能命中。
    expect(beginAt(2, { x: 500, y: 640 }).kind).toBe('annotation');
    expect(session.getState().selection).toEqual({
      kind: 'whole',
      measurementId: 'ts',
    });
  });

  it('pans over the body of a bound CSS while keeping its endpoints editable and taps selectable', async () => {
    const css: MeasurementData = {
      id: 'css',
      type: 'css',
      value: '1°',
      keypointSynced: true,
      points: [
        { x: 250, y: 1200 },
        { x: 650, y: 1200 },
      ],
    };
    const { session } = await setup(image(document([css])));
    const interaction = new CanvasInteraction(session);
    const context = {
      imageScale: 1.5,
      imagePosition: { x: 40, y: -70 },
      imageNaturalSize: { width: 1000, height: 2000 },
      containerSize: { width: 400, height: 800 },
    };
    const sample = (point: Point) => ({
      ...imageToScreen(point, context),
      translationX: 0,
      translationY: 0,
    });
    const middle = sample({ x: 450, y: 1200 });
    expect(interaction.begin(1, middle, context).kind).toBe('viewport');
    expect(session.getState().selection).toBeNull();
    interaction.end(1, middle);
    interaction.tap(middle, context);
    expect(session.getState().selection).toEqual({
      kind: 'whole',
      measurementId: 'css',
    });
    expect(interaction.begin(2, sample(css.points[0]), context).kind).toBe(
      'annotation'
    );
    expect(session.getState().selection).toEqual({
      kind: 'point',
      measurementId: 'css',
      pointIndex: 0,
    });
  });

  it('completes a short viewport pan even if release precedes the UI hit-test response', async () => {
    const { session } = await setup();
    const interaction = new CanvasInteraction(session);
    const context = {
      imageScale: 1.5,
      imagePosition: { x: 15, y: -20 },
      imageNaturalSize: { width: 1000, height: 2000 },
      containerSize: { width: 400, height: 800 },
    };
    const sample = { x: 200, y: 100, translationX: 0, translationY: 0 };
    expect(interaction.begin(1, sample, context).kind).toBe('viewport');
    expect(
      interaction.end(1, {
        ...sample,
        x: 222,
        y: 112,
        translationX: 22,
        translationY: 12,
      })
    ).toEqual({ imageScale: 1.5, imagePosition: { x: 37, y: -8 } });
    expect(session.getState().history?.past).toHaveLength(0);
  });

  it('flushes the final shape preview and cancels an interrupted shape without a history entry', async () => {
    const { session } = await setup();
    const interaction = new CanvasInteraction(session);
    const context = {
      imageScale: 1,
      imagePosition: { x: 0, y: 0 },
      imageNaturalSize: { width: 1000, height: 2000 },
      containerSize: { width: 1000, height: 2000 },
    };
    session.chooseTool('rectangle');
    const start = { x: 100, y: 200, translationX: 0, translationY: 0 };
    expect(interaction.begin(1, start, context).kind).toBe('shape');
    interaction.move(1, { ...start, x: 200, y: 300 });
    interaction.cancel(1);
    expect(session.getState().drawingPreview).toEqual([]);
    expect(session.getState().history?.past).toHaveLength(0);
    interaction.begin(2, start, context);
    interaction.move(2, { ...start, x: 200, y: 300 });
    interaction.end(2, { ...start, x: 400, y: 500 });
    expect(session.snapshot?.measurements[0].points).toEqual([
      { x: 100, y: 200 },
      { x: 400, y: 500 },
    ]);
    expect(session.getState().history?.past).toHaveLength(1);
    expect(session.getState().drawing).toBeNull();
    session.undo();
    expect(session.snapshot?.measurements).toEqual([]);
  });

  it('propagates existing manual point bindings and preserves unrelated stored values', async () => {
    const first: MeasurementData = {
      id: 'a',
      type: 'aux-length',
      value: '100mm',
      points: points.slice(0, 2),
    };
    const second: MeasurementData = {
      id: 'b',
      type: 'aux-length',
      value: '100mm',
      points: points.slice(0, 2),
    };
    const unrelated: MeasurementData = {
      id: 'legacy',
      type: 'cobb1',
      value: 'AI历史值',
      points: points.slice(0, 4),
    };
    const source = document([first, second, unrelated]);
    source.pointBindings = {
      schemaVersion: 2,
      syncGroups: [
        {
          id: 'manual',
          name: '共享点',
          source: 'manual',
          color: '#FF0000',
          members: [
            createManualPointRef(first, 0)!,
            createManualPointRef(second, 0)!,
          ],
        },
      ],
    };
    const { session, gateway } = await setup(image(source));
    session.beginDrag({ kind: 'point', measurementId: 'a', pointIndex: 0 });
    session.moveDrag({ x: 130, y: 160 });
    session.endDrag();
    expect(session.snapshot?.measurements[1].points[0]).toEqual({
      x: 130,
      y: 160,
    });
    expect(session.snapshot?.measurements[2].value).toBe('AI历史值');
    expect(await session.save()).toBe(true);
    expect(gateway.save.mock.calls[0][0].annotation.pointBindings).toEqual(
      source.pointBindings
    );
  });

  it('writes explicitly selected lateral Cobb endpoints back to the correct keypoints', async () => {
    const { session } = await setup(
      image(document(), { description: '侧位X光片' })
    );
    session.chooseTool('lateral-cobb', {
      cobbEndpoints: { upperVertebra: 'T2', lowerVertebra: 'T5' },
    });
    points.slice(0, 4).forEach(point => session.placePoint(point, 1));
    const measurement = session.snapshot!.measurements[0];
    expect(measurement).toMatchObject({
      upperVertebra: 'T2',
      lowerVertebra: 'T5',
    });
    session.beginDrag({
      kind: 'point',
      measurementId: measurement.id,
      pointIndex: 2,
    });
    session.moveDrag({ x: 150, y: 350 });
    session.endDrag();
    expect(
      session.snapshot?.keypoints.find(k => k.id === 'T5-3')?.point
    ).toEqual({ x: 150, y: 350 });
  });

  it('reads server annotation and saves original coordinates over a smaller thumbnail', async () => {
    const source = document([
      {
        id: 'existing',
        type: 'Cobb1',
        value: '10°',
        points: points.slice(0, 4),
      },
    ]);
    source.vertebraeLayer = [
      {
        label: 'C7',
        corners: points.slice(0, 4) as [Point, Point, Point, Point],
        confidence: 0.9,
        source: AnnotationSource.AI,
      },
    ];
    const { session, gateway } = await setup(
      image(source, { file_type: 'TIFF' }),
      true
    );
    expect(session.getState().imageSize).toEqual({ width: 1000, height: 2000 });
    const before = session.snapshot!;
    draw(session, 'aux-length', [
      { x: 400, y: 1200 },
      { x: 500, y: 1200 },
    ]);
    expect(session.getState().dirty).toBe(true);
    expect(await session.save()).toBe(true);
    const input = gateway.save.mock.calls[0][0];
    expect(input.expectedVersion).toBe(7);
    expect(input.annotation.imageWidth).toBe(1000);
    expect(input.annotation.imageHeight).toBe(2000);
    expect(
      input.annotation.measurements.find(m => m.id === 'existing')?.points
    ).toEqual(before.measurements[0].points);
    expect(input.annotation.measurements.at(-1)?.points).toEqual([
      { x: 400, y: 1200 },
      { x: 500, y: 1200 },
    ]);
    expect(input.annotation.vertebraeLayer).toEqual(before.vertebraeLayer);
    expect(input.annotation.reportText).toBe('已有报告');
    expect(session.getState()).toMatchObject({
      annotationVersion: 8,
      dirty: false,
      saving: false,
    });
    const reopened = await setup(
      image(input.annotation, { annotation_version: 8 })
    );
    expect(reopened.session.snapshot?.measurements).toEqual(
      input.annotation.measurements
    );
  });

  it('records an entire point drag as one undoable change and cancels interrupted drags', async () => {
    const { session } = await setup(
      image(
        document([
          {
            id: 'line',
            type: 'aux-length',
            value: '100mm',
            points: points.slice(0, 2),
          },
        ])
      )
    );
    const before = structuredClone(session.snapshot);
    session.beginDrag({ kind: 'point', measurementId: 'line', pointIndex: 0 });
    for (let x = 101; x < 120; x++) session.moveDrag({ x, y: 150 });
    session.endDrag();
    expect(session.getState().history?.past).toHaveLength(1);
    expect(session.snapshot?.measurements[0].points[0]).toEqual({
      x: 119,
      y: 150,
    });
    session.undo();
    expect(session.snapshot).toEqual(before);
    expect(session.getState().dirty).toBe(false);
    session.redo();
    expect(session.snapshot?.measurements[0].points[0]).toEqual({
      x: 119,
      y: 150,
    });
    const moved = structuredClone(session.snapshot);
    session.beginDrag({ kind: 'point', measurementId: 'line', pointIndex: 0 });
    session.moveDrag({ x: 500, y: 500 });
    session.cancelDrag();
    expect(session.snapshot).toEqual(moved);
    expect(session.getState().history?.past).toHaveLength(1);
  });

  it('synchronizes an edited medical point with its keypoint and reopens with the same geometry', async () => {
    const { session, gateway } = await setup(
      image(
        document([
          {
            id: 't1',
            type: 't1-tilt',
            value: '5°',
            points: points.slice(0, 2),
            keypointSynced: true,
          },
        ])
      )
    );
    session.beginDrag({ kind: 'point', measurementId: 't1', pointIndex: 0 });
    session.moveDrag({ x: 120, y: 150 });
    session.endDrag();
    expect(
      session.snapshot?.keypoints.find(k => k.id === 'T1-1')?.point
    ).toEqual({ x: 120, y: 150 });
    expect(session.snapshot?.measurements[0].value).not.toBe('5°');
    expect(await session.save()).toBe(true);
    const saved = gateway.save.mock.calls[0][0].annotation;
    const reopened = await setup(image(saved));
    expect(reopened.session.snapshot?.measurements[0].points).toEqual(
      session.snapshot?.measurements[0].points
    );
    expect(
      reopened.session.snapshot?.keypoints.find(k => k.id === 'T1-1')?.point
    ).toEqual({ x: 120, y: 150 });
  });

  it('keeps drafts separate from saved facts and rejects incomplete drawing saves', async () => {
    const { session, gateway } = await setup();
    const before = structuredClone(session.snapshot);
    session.chooseTool('cobb');
    session.placePoint(points[0], 1);
    expect(await session.save()).toBe(false);
    expect(gateway.save).not.toHaveBeenCalled();
    session.cancelDrawing();
    expect(session.snapshot).toEqual(before);
    expect(session.getState().dirty).toBe(false);
    expect(session.getState().history?.past).toHaveLength(0);
  });

  it.each([
    ['T2', 8, 'c7pl'],
    ['T12', 6, 'csvl'],
  ] as const)(
    'uses the shared AVT placement sequence for %s',
    async (vertebra, clicks, reference) => {
      const { session } = await setup();
      session.chooseTool('avt', { avtTarget: { type: 'vertebra', vertebra } });
      for (let index = 0; index < clicks; index++)
        session.placePoint(points[index], 1);
      expect(session.getState().drawing).toBeNull();
      expect(
        session.snapshot?.measurements.find(m => m.type.toLowerCase() === 'avt')
      ).toMatchObject({
        type: 'avt',
        avtMetadata: {
          schemaVersion: 2,
          target: { type: 'vertebra', vertebra },
          referenceLine: reference,
        },
      });
      expect(session.getState().history?.past).toHaveLength(1);
      session.chooseTool('avt', { avtTarget: { type: 'vertebra', vertebra } });
      expect(session.getState().drawing).toBeNull();
      expect(
        session.snapshot?.measurements.filter(
          m => m.type.toLowerCase() === 'avt'
        )
      ).toHaveLength(1);
      expect(
        session.snapshot?.measurements.some(m => m.type.toLowerCase() === 'css')
      ).toBe(reference === 'csvl');
      session.undo();
      expect(session.snapshot?.keypoints).toHaveLength(0);
    }
  );

  it('closes a polygon and constrains auxiliary lines using shared rules', async () => {
    const { session } = await setup();
    draw(session, 'polygon', [...points.slice(0, 3), points[0]]);
    expect(session.snapshot?.measurements[0].points).toHaveLength(3);
    draw(session, 'aux-horizontal-line', [
      { x: 50, y: 60 },
      { x: 300, y: 220 },
    ]);
    expect(session.snapshot?.measurements[1].points[1]).toEqual({
      x: 300,
      y: 60,
    });
    const id = session.snapshot!.measurements[1].id;
    session.beginDrag({ kind: 'point', measurementId: id, pointIndex: 1 });
    session.moveDrag({ x: 500, y: 300 });
    session.endDrag();
    expect(session.snapshot?.measurements[1].points[1]).toEqual({
      x: 500,
      y: 60,
    });
  });

  it('derives CSS after TTS, records one history action and preserves bidirectional sync after saving', async () => {
    const { session, gateway } = await setup();
    session.chooseTool('tts');
    points.slice(0, 3).forEach(p => session.placePoint(p, 1));
    expect(session.snapshot?.measurements).toHaveLength(0);
    session.cancelDrawing();
    expect(session.snapshot?.keypoints).toHaveLength(0);
    draw(session, 'tts', points.slice(0, 4));
    const tts = session.snapshot!.measurements.find(
      m => m.type.toLowerCase() === 'tts'
    )!;
    const css = session.snapshot!.measurements.find(
      m => m.type.toLowerCase() === 'css'
    )!;
    expect(css.points).toEqual(tts.points.slice(2));
    expect(session.snapshot!.measurements).toHaveLength(2);
    expect(session.getState().history?.past).toHaveLength(1);
    session.undo();
    expect(session.snapshot?.measurements).toHaveLength(0);
    expect(session.snapshot?.keypoints).toHaveLength(0);
    session.redo();
    expect(session.snapshot?.measurements).toHaveLength(2);
    session.chooseTool('css');
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().selection).toMatchObject({
      measurementId: css.id,
    });
    expect(await session.save()).toBe(true);
    const reopened = (
      await setup(image(gateway.save.mock.calls[0][0].annotation))
    ).session;
    reopened.beginDrag({ kind: 'point', measurementId: tts.id, pointIndex: 2 });
    reopened.moveDrag({ x: 160, y: 480 });
    reopened.endDrag();
    expect(
      reopened.snapshot?.measurements.find(m => m.id === css.id)?.points[0]
    ).toEqual({ x: 160, y: 480 });
    reopened.beginDrag({ kind: 'point', measurementId: css.id, pointIndex: 1 });
    reopened.moveDrag({ x: 350, y: 500 });
    reopened.endDrag();
    expect(
      reopened.snapshot?.measurements.find(m => m.id === tts.id)?.points[3]
    ).toEqual({ x: 350, y: 500 });
    expect(reopened.snapshot?.measurements).toHaveLength(2);

    // 重开/拖动不触发新增；已保存但缺少 CSS 的标注也不能在拖动中突然多出一项。
    const saved = gateway.save.mock.calls[0][0].annotation;
    const onlyTts = {
      ...saved,
      measurements: saved.measurements.filter(m => m.id === tts.id),
    };
    const withoutCss = (await setup(image(onlyTts))).session;
    withoutCss.beginDrag({
      kind: 'point',
      measurementId: tts.id,
      pointIndex: 2,
    });
    withoutCss.moveDrag({ x: 160, y: 490 });
    withoutCss.endDrag();
    expect(withoutCss.snapshot?.measurements).toHaveLength(1);
  });

  it('reuses AVT reference points, keeps disc anchors horizontal, and synchronizes the reference after reopening', async () => {
    const { session, gateway } = await setup();
    draw(session, 'css', [
      { x: 100, y: 600 },
      { x: 300, y: 630 },
    ]);
    const existingKeypoints = structuredClone(session.snapshot!.keypoints);
    const target = {
      type: 'disc',
      upperVertebra: 'T12',
      lowerVertebra: 'L1',
    } as const;
    session.chooseTool('avt', { avtTarget: target });
    session.placePoint({ x: 400, y: 300 }, 1);
    session.placePoint({ x: 150, y: 450 }, 1);
    const avt = session.snapshot!.measurements.find(m => m.type === 'avt')!;
    expect(avt.points.slice(0, 2)).toEqual([
      { x: 150, y: 300 },
      { x: 400, y: 300 },
    ]);
    expect(avt.points).toHaveLength(4);
    expect(session.snapshot!.keypoints).toEqual(existingKeypoints);
    session.beginDrag({ kind: 'point', measurementId: avt.id, pointIndex: 0 });
    session.moveDrag({ x: 170, y: 320 });
    session.endDrag();
    expect(
      session.snapshot?.measurements
        .find(m => m.id === avt.id)
        ?.points.slice(0, 2)
    ).toEqual([
      { x: 170, y: 320 },
      { x: 400, y: 320 },
    ]);
    expect(await session.save()).toBe(true);
    const reopened = (
      await setup(image(gateway.save.mock.calls[0][0].annotation))
    ).session;
    reopened.beginDrag({ kind: 'keypoint', keypointId: 'SR' });
    reopened.moveDrag({ x: 350, y: 650 });
    reopened.endDrag();
    expect(
      reopened.snapshot?.measurements.find(m => m.id === avt.id)?.points[2]
    ).toEqual({ x: 350, y: 650 });
    reopened.chooseTool('avt', { avtTarget: target });
    expect(reopened.getState().drawing).toBeNull();
    expect(
      reopened.snapshot?.measurements.filter(m => m.type === 'avt')
    ).toHaveLength(1);
  });

  it('keeps a unique measurement unique and selects the existing instance', async () => {
    const { session } = await setup(
      image(
        document([
          { id: 'ca', type: 'ca', value: '2°', points: points.slice(0, 2) },
        ])
      )
    );
    session.chooseTool('ca');
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().selection).toMatchObject({ measurementId: 'ca' });
    expect(session.snapshot?.measurements).toHaveLength(1);
  });

  it('recalculates calibrated distances without changing the drawing geometry', async () => {
    const { session } = await setup();
    draw(session, 'aux-length', [
      { x: 400, y: 1200 },
      { x: 500, y: 1200 },
    ]);
    expect(session.snapshot?.measurements[0].value).toBe('50.00mm');
    session.setStandardDistance('200');
    expect(session.snapshot?.measurements[0].value).toBe('100.00mm');
    const originalPoints = structuredClone(
      session.snapshot?.measurements[0].points
    );
    draw(session, 'calibration', [
      { x: 100, y: 1600 },
      { x: 500, y: 1600 },
    ]);
    expect(session.snapshot?.measurements[0].value).toBe('50.00mm');
    expect(session.snapshot?.measurements[0].points).toEqual(originalPoints);
    session.undo();
    expect(session.snapshot?.measurements[0].value).toBe('100.00mm');
  });

  it('supports bilateral pelvis and keeps PI/PT geometry together when a radius changes', async () => {
    const { session } = await setup(
      image(document(), { description: '侧位X光片' })
    );
    session.chooseTool('pi', { pelvicMode: 'bilateral' });
    points.slice(0, 6).forEach(p => session.placePoint(p, 1));
    expect(
      session.snapshot?.measurements[0].pelvicMetadata?.femoralHeadMode
    ).toBe('bilateral');
    session.chooseTool('pt', { pelvicMode: 'bilateral' });
    expect(session.getState().drawing).toBeNull();
    expect(session.snapshot?.measurements).toHaveLength(3);
    const id = session.snapshot!.measurements[0].id;
    session.beginDrag({ kind: 'point', measurementId: id, pointIndex: 1 });
    session.moveDrag({ x: 350, y: 150 });
    session.endDrag();
    expect(session.snapshot?.measurements[0].points).toEqual(
      session.snapshot?.measurements.find(m => m.type.toLowerCase() === 'pt')
        ?.points
    );
    session.select({ kind: 'whole', measurementId: id });
    session.deleteSelected();
    expect(
      session.snapshot?.measurements.map(m => m.type.toLowerCase())
    ).toEqual(['ss']);
    session.undo();
    expect(session.snapshot?.measurements).toHaveLength(3);
  });

  it('retains a failed or conflicting save and never retries with a newer version automatically', async () => {
    const { session, gateway } = await setup();
    draw(session, 'aux-length', points.slice(0, 2));
    gateway.save.mockRejectedValueOnce(
      new ApiClientError('service unavailable', { status: 503 })
    );
    expect(await session.save()).toBe(false);
    expect(session.getState()).toMatchObject({
      annotationVersion: 7,
      dirty: true,
      saving: false,
      conflict: false,
    });
    gateway.save.mockRejectedValueOnce(
      new ApiClientError('conflict', { status: 409 })
    );
    expect(await session.save()).toBe(false);
    expect(session.getState()).toMatchObject({
      annotationVersion: 7,
      dirty: true,
      saving: false,
      conflict: true,
    });
    expect(await session.save()).toBe(false);
    expect(gateway.save).toHaveBeenCalledTimes(2);
    expect(session.snapshot?.measurements).toHaveLength(1);
  });

  it('blocks concurrent edits and duplicate saves while a server save is pending', async () => {
    const { session, gateway } = await setup();
    draw(session, 'aux-length', points.slice(0, 2));
    let finish!: (result: { annotation_version: number }) => void;
    gateway.save.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const saving = session.save();
    expect(await session.save()).toBe(false);
    session.clear();
    expect(session.snapshot?.measurements).toHaveLength(1);
    finish({ annotation_version: 9 });
    await saving;
    expect(gateway.save).toHaveBeenCalledTimes(1);
    expect(session.getState()).toMatchObject({
      annotationVersion: 9,
      dirty: false,
    });
  });

  it('refuses unknown document versions and thumbnails without original dimensions', async () => {
    const invalid = image(null);
    invalid.annotation = { schemaVersion: 999, measurements: [] };
    const first = await setup(invalid);
    expect(first.session.getState().status).toBe('error');
    const legacy = document();
    delete legacy.imageWidth;
    delete legacy.imageHeight;
    const second = await setup(image(legacy, { file_type: 'TIFF' }), true);
    expect(second.session.editable).toBe(false);
    expect(await second.session.save()).toBe(false);
    expect(second.gateway.save).not.toHaveBeenCalled();
    expect(
      decodeAnnotationDocument(second.session.getState().image?.annotation)
        ?.imageWidth
    ).toBeUndefined();
  });

  it('ignores a completed load after the screen session has been cancelled', async () => {
    let resolve!: (value: ImageFileResponse) => void;
    const gateway: ImageEditorGateway = {
      measure: vi.fn(),
      generate: vi.fn(),
      getImage: () =>
        new Promise(r => {
          resolve = r;
        }),
      getPreview: async () => ({ uri: 'test://image', isThumbnail: false }),
      save: vi.fn(),
    };
    const session = new ImageEditorSession(42, gateway);
    const pending = session.load();
    session.cancelPending();
    resolve(image(document()));
    await pending;
    expect(session.getState().status).toBe('loading');
    expect(session.snapshot).toBeNull();
  });
});

describe('AI and report application workflow', () => {
  const prediction = {
    imageId: '42',
    imageWidth: 1000,
    imageHeight: 2000,
    measurements: [
      {
        type: 'CA',
        points: [
          { x: 100, y: 200 },
          { x: 300, y: 210 },
        ],
        value: '2.86°',
      },
    ],
  };
  it('applies real AI data as one undoable draft and saves the generated report with the document version', async () => {
    const { session, gateway } = await setup();
    gateway.measure.mockResolvedValue(prediction);
    expect(await session.analyze()).toBe(true);
    expect(session.snapshot?.measurements[0].value).toBe('2.86°');
    expect(gateway.save).not.toHaveBeenCalled();
    session.undo();
    expect(session.snapshot?.measurements).toEqual([]);
    expect(session.getState().dirty).toBe(false);
    session.redo();
    expect(await session.generateReport()).toBe(true);
    expect(gateway.generate).toHaveBeenCalledWith(
      expect.objectContaining({
        imageId: '42',
        measurements: [expect.objectContaining({ value: '2.86°' })],
      })
    );
    session.undo();
    expect(session.getState().dirty).toBe(true); // Report changes survive measurement undo.
    session.redo();
    expect(await session.save()).toBe(true);
    expect(gateway.save).toHaveBeenCalledWith(
      expect.objectContaining({
        expectedVersion: 7,
        annotation: expect.objectContaining({ reportText: '生成报告' }),
      })
    );
    expect(session.getState().dirty).toBe(false);
  });
  it('补全保留手工点和绑定，重复请求不占用撤销步骤，保存重开仍使用最终点位', async () => {
    const { session, gateway } = await setup();
    expect(session.aiActionLabel).toBe('AI 测量');
    draw(session, 'ca', points.slice(0, 2));
    draw(session, 'aux-length', points.slice(2, 4));
    const [ca, line] = session.snapshot!.measurements;
    expect(
      session.bindPoints([
        { annotationId: line.id, pointIndex: 0 },
        { annotationId: ca.id, pointIndex: 0 },
      ])
    ).toBe(true);
    const before = session.snapshot!;
    expect(session.aiActionLabel).toBe('AI 补全');
    gateway.measure.mockResolvedValue({
      ...prediction,
      vertebrae: ['CL', 'CR', 'IL', 'IR'].map((label, index) => {
        const point = points[index + 4];
        return {
          label,
          corners: [point, point, point, point],
          confidence: 0.8,
          source: AnnotationSource.AI,
        };
      }),
    });
    expect(await session.analyze()).toBe(true);
    const filled = session.snapshot!;
    expect(filled.measurements).toEqual([
      ...before.measurements,
      expect.objectContaining({ type: 'PO' }),
    ]);
    expect(filled.pointBindings).toEqual(before.pointBindings);
    expect(filled.keypoints).toEqual(expect.arrayContaining(before.keypoints));
    expect(session.getState().message).toMatchObject({
      action: 'undo-ai-fill',
    });
    expect(await session.analyze()).toBe(false);
    expect(session.getState().message).toEqual({ text: '没有可补全的项目' });
    session.undo();
    expect(session.snapshot).toEqual(before);
    session.redo();
    expect(session.snapshot).toEqual(filled);
    expect(await session.save()).toBe(true);
    const reopened = await setup(
      image(gateway.save.mock.calls[0][0].annotation)
    );
    expect(reopened.session.snapshot?.keypoints).toEqual(filled.keypoints);
    expect(reopened.session.snapshot?.pointBindings).toEqual(
      filled.pointBindings
    );
  });
  it('keeps annotations and report when AI or report generation fails', async () => {
    const { session, gateway } = await setup();
    const before = session.snapshot;
    gateway.measure.mockRejectedValue(new Error('AI unavailable'));
    expect(await session.analyze()).toBe(false);
    expect(session.snapshot).toEqual(before);
    expect(session.getState().working).toBeNull();
    gateway.measure.mockResolvedValue(prediction);
    await session.analyze();
    gateway.generate.mockRejectedValue(new Error('report unavailable'));
    expect(await session.generateReport()).toBe(false);
    expect(session.getState().reportText).toBe('已有报告');
    expect(gateway.save).not.toHaveBeenCalled();
  });
  it('blocks edits and duplicate AI requests while pending and ignores the result after reload', async () => {
    const { session, gateway } = await setup();
    let finish!: (value: typeof prediction) => void;
    gateway.measure.mockImplementation(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const pending = session.analyze();
    expect(session.editable).toBe(false);
    expect(await session.analyze()).toBe(false);
    expect(await session.save()).toBe(false);
    await session.load();
    finish(prediction);
    expect(await pending).toBe(false);
    expect(session.snapshot?.measurements).toEqual([]);
  });
  it('uses model original dimensions to initialize a TIFF document, never thumbnail dimensions', async () => {
    const legacy = document();
    delete legacy.imageWidth;
    delete legacy.imageHeight;
    const { session, gateway } = await setup(
      image(legacy, { file_type: 'TIFF' }),
      true
    );
    expect(session.editable).toBe(false);
    gateway.measure.mockResolvedValue(prediction);
    expect(await session.analyze()).toBe(true);
    expect(session.editable).toBe(true);
    expect(await session.save()).toBe(true);
    expect(gateway.save).toHaveBeenCalledWith(
      expect.objectContaining({
        annotation: expect.objectContaining({
          imageWidth: 1000,
          imageHeight: 2000,
        }),
      })
    );
  });
});

describe('manual binding application', () => {
  it('merges chosen points using the last anchor, persists and undoes the binding atomically', async () => {
    const measurements: MeasurementData[] = [
      {
        id: 'a',
        type: 'distance',
        points: [
          { x: 10, y: 20 },
          { x: 50, y: 20 },
        ],
        value: '20mm',
      },
      {
        id: 'b',
        type: 'distance',
        points: [
          { x: 100, y: 120 },
          { x: 200, y: 120 },
        ],
        value: '50mm',
      },
    ];
    const { session, gateway } = await setup(image(document(measurements)));
    expect(
      session.bindPoints([
        { annotationId: 'a', pointIndex: 0 },
        { annotationId: 'b', pointIndex: 0 },
      ])
    ).toBe(true);
    expect(session.snapshot?.measurements[0].points[0]).toEqual({
      x: 100,
      y: 120,
    });
    expect(session.snapshot?.pointBindings.syncGroups).toHaveLength(1);
    session.undo();
    expect(session.snapshot?.measurements[0].points[0]).toEqual({
      x: 10,
      y: 20,
    });
    expect(session.snapshot?.pointBindings.syncGroups).toEqual([]);
    session.redo();
    await session.save();
    expect(
      gateway.save.mock.calls[0][0].annotation.pointBindings
    ).toMatchObject({
      syncGroups: [
        {
          members: [
            expect.objectContaining({ annotationId: 'a' }),
            expect.objectContaining({ annotationId: 'b' }),
          ],
        },
      ],
    });
    session.removeBinding();
    expect(session.snapshot?.pointBindings.syncGroups).toEqual([]);
  });
});

describe('手动关键点绘制', () => {
  it('按组补齐缺失点，逐点撤销并随标注文档保存和恢复', async () => {
    const { session, gateway } = await setup();
    draw(session, 'keypoint:T1-1', [points[0]]);
    session.chooseTool('keypoint-group:T1');
    expect(session.hint).toContain('T1-2');
    expect(await session.save()).toBe(false);
    session.placePoint(points[1], 1);
    expect(session.snapshot?.keypoints.map(point => point.id)).toEqual([
      'T1-1',
      'T1-2',
    ]);
    expect(
      session.snapshot?.measurements.some(item => item.type === 'T1 Tilt')
    ).toBe(true);
    expect(session.hint).toContain('T1-3');
    session.placePoint(points[2], 1);
    session.placePoint(points[3], 1);
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().tool).toBe('keypoint');
    expect(session.snapshot?.keypoints).toHaveLength(4);
    session.undo();
    expect(session.snapshot?.keypoints.map(point => point.id)).toEqual([
      'T1-1',
      'T1-2',
      'T1-3',
    ]);
    session.redo();
    expect(session.snapshot?.keypoints).toHaveLength(4);
    expect(await session.save()).toBe(true);
    const saved = gateway.save.mock.calls[0][0].annotation;
    const restored = await setup(image(saved));
    expect(restored.session.snapshot?.keypoints).toEqual(
      session.snapshot?.keypoints
    );
    expect(saved.reportText).toBe('已有报告');
  });

  it('连续标点中允许一键补全，退出已补齐的序列并保持关键点可见', async () => {
    const { session, gateway } = await setup();
    session.chooseTool('keypoint-group:T1');
    session.placePoint(points[0], 1);
    expect(session.canAnalyze).toBe(true);
    gateway.measure.mockResolvedValue({
      measurements: [],
      vertebrae: [
        {
          label: 'T1',
          corners: [{ x: 108, y: 105 }, points[1], points[2], points[3]],
          confidence: 0.9,
          source: AnnotationSource.AI,
        },
      ],
    });
    expect(await session.analyze()).toBe(true);
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().tool).toBe('keypoint');
    expect(session.snapshot?.keypoints).toHaveLength(4);
    expect(session.snapshot?.measurements[0].points).toEqual(
      points.slice(0, 2)
    );
    session.undo();
    expect(session.snapshot?.keypoints.map(k => k.point)).toEqual([points[0]]);
  });

  it('取消连续绘制保留已落点，取消后仍可编辑且可撤销该点', async () => {
    const { session } = await setup();
    session.chooseTool('keypoint-group:C7');
    session.placePoint(points[0], 1);
    session.cancelDrawing();
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().tool).toBe('keypoint');
    expect(session.snapshot?.keypoints.map(point => point.id)).toEqual([
      'C7-1',
    ]);
    expect(session.getState().dirty).toBe(true);
    session.undo();
    expect(session.snapshot?.keypoints).toEqual([]);
    expect(session.getState().dirty).toBe(false);
  });

  it('已有点、完整组和非当前检查类型的点不能重复或越界绘制', async () => {
    const { session } = await setup();
    draw(session, 'keypoint-group:T1', points.slice(0, 4));
    const before = session.snapshot;
    for (const tool of [
      'keypoint:T1-1',
      'keypoint-group:T1',
      'keypoint:CFH',
      'keypoint:unknown',
    ]) {
      session.chooseTool(tool);
      expect(session.getState().drawing).toBeNull();
      expect(session.getState().error).not.toBe('');
      expect(session.snapshot).toEqual(before);
    }
    session.chooseTool('t1-tilt');
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().message).toContain('该测量已存在');
  });

  it.each(['CFH', 'FH-1'])('侧位的 %s 与另一股骨头模式互斥', async id => {
    const { session } = await setup(
      image(document(), { description: '侧位X光片' })
    );
    draw(session, `keypoint:${id}`, [points[0]]);
    session.chooseTool(id === 'CFH' ? 'keypoint-group:FH' : 'keypoint:CFH');
    expect(session.getState().drawing).toBeNull();
    expect(session.getState().error).toContain('另一种股骨头模式');
    expect(session.snapshot?.keypoints.map(point => point.id)).toEqual([id]);
  });

  it('双股骨头和骶骨组连续补点，单点支持姿态点', async () => {
    const { session } = await setup(
      image(document(), { description: '侧位X光片' })
    );
    draw(session, 'keypoint-group:FH', points.slice(0, 2));
    draw(session, 'keypoint-group:S1', points.slice(2, 4));
    expect(session.snapshot?.keypoints.map(point => point.id)).toEqual(
      expect.arrayContaining(['FH-1', 'FH-2', 'S1-1', 'S1-2'])
    );
    expect(
      session.snapshot?.measurements.some(item => item.type === 'PI')
    ).toBe(true);
    const anterior = await setup();
    draw(anterior.session, 'keypoint:IL', [points[0]]);
    expect(anterior.session.snapshot?.keypoints[0].id).toBe('IL');
    anterior.session.chooseTool('keypoint-group:pose');
    expect(anterior.session.getState().drawing).toBeNull();
  });
});

describe('纠正和派生模式的编辑事务', () => {
  it('纠正与标签偏移各作为一步历史，可保存并恢复测量端椎', async () => {
    const { session, gateway } = await setup();
    draw(session, 'keypoint-group:T1', points.slice(0, 4));
    draw(session, 'keypoint-group:T2', points.slice(4, 8));
    expect(session.deriveCobb('T1', 'T2')).toBe(true);
    await session.save();
    const baseline = session.snapshot;
    const historyLength = session.getState().history!.past.length;
    expect(
      session.rectifyVertebra('T1', [
        { from: 1, to: 2 },
        { from: 2, to: 1 },
        { from: 3, to: 3 },
        { from: 4, to: 4 },
      ])
    ).toBe(true);
    expect(session.getState().history!.past.length).toBe(historyLength + 1);
    expect(session.getState().dirty).toBe(true);
    session.undo();
    expect(session.snapshot).toEqual(baseline);
    expect(session.getState().dirty).toBe(false);
    session.redo();
    expect(
      session.snapshot?.keypoints.find(item => item.id === 'T1-1')?.point
    ).toEqual(points[1]);
    session.undo();
    expect(
      session.offsetVertebrae({
        startVertebra: 'T1',
        endVertebra: 'T2',
        direction: 'down',
        offset: 1,
      })
    ).toBe(true);
    const shifted = session.snapshot;
    expect(
      shifted?.measurements.find(item => item.upperVertebra === 'T2')
    ).toMatchObject({ lowerVertebra: 'T3' });
    session.undo();
    expect(session.snapshot).toEqual(baseline);
    session.redo();
    expect(session.snapshot).toEqual(shifted);
    expect(await session.save()).toBe(true);
    const saved = gateway.save.mock.calls.at(-1)![0].annotation;
    const reopened = await setup(image(saved));
    expect(reopened.session.snapshot?.keypoints).toEqual(shifted?.keypoints);
    expect(
      reopened.session.snapshot?.measurements.some(
        item => item.upperVertebra === 'T2' && item.lowerVertebra === 'T3'
      )
    ).toBe(true);
  });

  it('Cobb 派生可独立撤销重做，无效操作保持历史和保存状态', async () => {
    const { session } = await setup();
    draw(session, 'keypoint-group:T1', points.slice(0, 4));
    draw(session, 'keypoint-group:T3', points.slice(4, 8));
    await session.save();
    const baseline = session.snapshot;
    expect(session.deriveCobb('T1', 'T3')).toBe(true);
    const derived = session.snapshot;
    session.undo();
    expect(session.snapshot).toEqual(baseline);
    expect(session.getState().dirty).toBe(false);
    session.redo();
    expect(session.snapshot).toEqual(derived);
    const historyLength = session.getState().history!.past.length;
    expect(session.deriveCobb('T1', 'T3')).toBe(false);
    expect(session.getState().error).toContain('不可重复派生');
    expect(session.snapshot).toEqual(derived);
    expect(session.getState().history!.past.length).toBe(historyLength);
    expect(
      session.offsetVertebrae({
        startVertebra: 'T1',
        endVertebra: 'T3',
        direction: 'down',
        offset: 0,
      })
    ).toBe(false);
    expect(session.snapshot).toEqual(derived);
    session.chooseTool('cobb');
    expect(
      session.rectifyVertebra('T1', [
        { from: 1, to: 2 },
        { from: 2, to: 1 },
        { from: 3, to: 3 },
        { from: 4, to: 4 },
      ])
    ).toBe(false);
    expect(session.snapshot).toEqual(derived);
  });
});

describe('测量列表中的 Cobb 端椎编辑', () => {
  it('每次修改独立撤销重做，保存恢复端椎与点位，重复选择不产生历史', async () => {
    const { session, gateway } = await setup();
    draw(session, 'cobb', points.slice(0, 4));
    const measurement = session.snapshot!.measurements[0];
    expect(
      session.updateCobbEndpoint(measurement.id, 'upperVertebra', 'T1')
    ).toBe(true);
    await session.save();
    const pending = session.snapshot;
    const count = session.getState().history!.past.length;
    expect(
      session.updateCobbEndpoint(measurement.id, 'lowerVertebra', 'T3')
    ).toBe(true);
    expect(session.getState().history!.past.length).toBe(count + 1);
    expect(session.getState().selection).toEqual({
      kind: 'whole',
      measurementId: measurement.id,
    });
    const bound = session.snapshot;
    session.undo();
    expect(session.snapshot).toEqual(pending);
    expect(session.getState().dirty).toBe(false);
    session.redo();
    expect(session.snapshot).toEqual(bound);
    const nextCount = session.getState().history!.past.length;
    expect(
      session.updateCobbEndpoint(measurement.id, 'lowerVertebra', 'T3')
    ).toBe(true);
    expect(session.getState().history!.past.length).toBe(nextCount);
    expect(
      session.updateCobbEndpoint(measurement.id, 'upperVertebra', 'T4')
    ).toBe(false);
    expect(session.snapshot).toEqual(bound);
    expect(session.getState().history!.past.length).toBe(nextCount);
    expect(await session.save()).toBe(true);
    const saved = gateway.save.mock.calls.at(-1)![0].annotation;
    const reopened = await setup(image(saved));
    expect(
      reopened.session.snapshot?.measurements.find(
        item => item.id === measurement.id
      )
    ).toMatchObject({
      upperVertebra: 'T1',
      lowerVertebra: 'T3',
      points: measurement.points,
      keypointSynced: true,
    });
    expect(reopened.session.snapshot?.keypoints).toEqual(bound?.keypoints);
    session.chooseTool('cobb');
    expect(
      session.updateCobbEndpoint(measurement.id, 'lowerVertebra', 'T5')
    ).toBe(false);
  });
});
