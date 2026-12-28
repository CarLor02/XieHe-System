import { expect, it } from 'vitest';
import {
  hasExistingAnnotations,
  mergeAiEditorState,
  type PreparedAiEditorState,
} from '../index';
import { createEmptyBindings, createManualPointRef } from '../../bindings';
import {
  AnnotationSource,
  type MeasurementData,
} from '../../shared/domain/contracts';
import type { AnnotationEditorSnapshot } from '../../editor';
import {
  keypointsToPersistedLayer,
  type KeypointAnnotation,
} from '../../keypoints';
import type { MeasurementValueCalculator } from '../../measurements';

const calculator: MeasurementValueCalculator = {
  calculateType: (_, points) => points.map(p => p.x).join('/'),
  calculateMeasurement: item => item.points.map(p => p.x).join('/'),
};
const examType = '正位X光片';
function point(
  id: string,
  x: number,
  source = AnnotationSource.AI
): KeypointAnnotation {
  return { id, point: { x, y: x + 5 }, confidence: 0.9, source };
}
function draft(
  measurements: MeasurementData[] = [],
  keypoints: KeypointAnnotation[] = []
): AnnotationEditorSnapshot {
  return {
    measurements,
    keypoints,
    vertebraeLayer: keypointsToPersistedLayer(keypoints),
    cfhAnnotation: null,
    aiMeasurementIds: [],
    standardDistance: 100,
    standardDistanceValue: '100',
    standardDistancePoints: [
      { x: 0, y: 0 },
      { x: 100, y: 0 },
    ],
    pointBindings: createEmptyBindings(),
  };
}
function prediction(
  keypoints: KeypointAnnotation[],
  measurements: MeasurementData[] = []
): PreparedAiEditorState {
  return {
    keypoints,
    measurements,
    vertebraeLayer: keypointsToPersistedLayer(keypoints),
    cfhAnnotation: null,
    showVertebraeLayer: true,
    imageSize: { width: 500, height: 700 },
  };
}
const manual = point('T1-1', 10, AnnotationSource.MANUAL);
const top = [point('T1-1', 15), point('T1-2', 25)];
const ca: MeasurementData = {
  id: 'ca',
  type: 'CA',
  value: '5°',
  points: [
    { x: 2, y: 1 },
    { x: 5, y: 4 },
  ],
};
const cobb: MeasurementData = {
  id: 'a',
  type: 'cobb3',
  value: '12°',
  upperVertebra: 'T1',
  lowerVertebra: 'L5',
  points: [],
};

it('使用最终关键点派生，保留手工绑定和历史 AI 项，重复补全不产生改动', () => {
  const line = { ...ca, id: 'line', type: 'distance' };
  const current = draft([ca, line], [manual, point('CL', 2), point('CR', 5)]);
  current.aiMeasurementIds = ['ca'];
  current.pointBindings.syncGroups.push({
    source: 'manual',
    id: 'group',
    name: 'A',
    color: 'blue',
    members: [createManualPointRef(ca, 0)!, createManualPointRef(line, 0)!],
  });
  const original = structuredClone(current);
  const prepared = prediction(
    [...top, point('CL', 12), point('CR', 17)],
    [{ ...ca, value: '9°' }]
  );
  const result = mergeAiEditorState({
    current,
    prepared,
    examType,
    calculator,
  });
  expect(current).toEqual(original);
  expect(result).toMatchObject({
    status: 'applied',
    addedKeypoints: 1,
    addedMeasurements: 1,
  });
  if (result.status !== 'applied') throw new Error('补全失败');
  const next = result.snapshot;
  expect(next.measurements).toEqual([
    ca,
    line,
    expect.objectContaining({
      type: 'T1 Tilt',
      value: '10/25',
      points: [manual.point, top[1].point],
    }),
  ]);
  expect(next.keypoints).toContainEqual(manual);
  expect(next.vertebraeLayer).toEqual(
    keypointsToPersistedLayer(next.keypoints)
  );
  expect(next.pointBindings).toEqual(original.pointBindings);
  expect(next.aiMeasurementIds).toEqual(['ca', next.measurements[2].id]);
  expect(
    mergeAiEditorState({ current: next, prepared, examType, calculator }).status
  ).toBe('unchanged');
});

it('按端椎去重并用最终端板点计算新 Cobb，曲位不派生正位项目', () => {
  const current = draft([cobb], [manual]);
  const prepared = prediction(
    [...top, point('T12-3', 50), point('T12-4', 70)],
    [
      { ...cobb, type: 'cobb1' },
      { ...cobb, type: 'cobb2', lowerVertebra: 'T12' },
      { ...cobb, lowerVertebra: 'T8' },
    ]
  );
  const result = mergeAiEditorState({
    current,
    prepared,
    examType: '左侧曲位',
    calculator,
  });
  expect(result).toMatchObject({
    status: 'applied',
    snapshot: {
      measurements: [
        cobb,
        { type: 'cobb4', value: '10/25/50/70', keypointSynced: true },
      ],
    },
  });
  const unknown = draft([{ ...cobb, upperVertebra: null }], [manual]);
  expect(
    mergeAiEditorState({
      current: unknown,
      prepared,
      examType: '左侧曲位',
      calculator,
    })
  ).toMatchObject({ snapshot: { measurements: unknown.measurements } });
});

it('侧位双股骨头不混入单 CFH，复用人工 S1 派生骨盆测量', () => {
  const current = draft(
    [],
    [
      point('FH-1', 50),
      point('FH-2', 100),
      point('S1-1', 30, AnnotationSource.MANUAL),
    ]
  );
  const prepared = prediction([
    point('S1-1', 31),
    point('S1-2', 80),
    point('CFH', 74),
  ]);
  const result = mergeAiEditorState({
    current,
    prepared,
    examType: '侧位X光片',
    calculator,
  });
  if (result.status !== 'applied') throw new Error('补全失败');
  expect(result.snapshot.cfhAnnotation).toBeNull();
  expect(result.snapshot.keypoints.map(item => item.id)).not.toContain('CFH');
  expect(
    result.snapshot.measurements.find(item => item.type === 'PI')
  ).toMatchObject({ pelvicMetadata: { femoralHeadMode: 'bilateral' } });
  expect(
    result.snapshot.measurements.find(item => item.type === 'SS')?.points[0]
  ).toEqual(current.keypoints[2].point);
});

it('空响应不改动，初测保留原值，已有同名关键点时仍可重新补回缺失项', () => {
  const current = draft();
  expect(hasExistingAnnotations(current)).toBe(false);
  expect(
    mergeAiEditorState({
      current,
      prepared: prediction(top, [ca]),
      examType,
      calculator,
    })
  ).toMatchObject({ snapshot: { measurements: [ca], standardDistance: 100 } });
  const onlyPoints = draft([], top);
  expect(hasExistingAnnotations(onlyPoints)).toBe(true);
  expect(
    mergeAiEditorState({
      current: onlyPoints,
      prepared: prediction([]),
      examType,
      calculator,
    }).status
  ).toBe('empty');
  expect(
    mergeAiEditorState({
      current: onlyPoints,
      prepared: prediction(top),
      examType,
      calculator,
    })
  ).toMatchObject({ addedMeasurements: 1, addedKeypoints: 0 });
});
