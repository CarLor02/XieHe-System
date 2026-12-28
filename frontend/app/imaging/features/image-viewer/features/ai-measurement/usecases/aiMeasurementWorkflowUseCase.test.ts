import { expect, it, jest } from '@jest/globals';

import { getColorForType } from '@xiehe/imaging-catalog/annotations';
import { AnnotationSource } from '@xiehe/imaging-core/contracts';
import type { PredictMeasurementsResponse } from '@/services/imageServices/aiMeasurementService';

jest.mock('@/services/imageServices', () => ({
  __esModule: true,
  getAiMeasurementsResponse: jest.fn(),
}));

const { getAiMeasurementsResponse: mockedGetAiMeasurementsResponse } =
  jest.requireMock('@/services/imageServices') as {
    getAiMeasurementsResponse: jest.MockedFunction<
      () => Promise<PredictMeasurementsResponse>
    >;
  };

const { runAiMeasurementWorkflow } = jest.requireActual<
  typeof import('@/app/imaging/features/image-viewer/features/ai-measurement/usecases/aiMeasurementWorkflowUseCase')
>(
  '@/app/imaging/features/image-viewer/features/ai-measurement/usecases/aiMeasurementWorkflowUseCase'
);

function cobbAiMeasurement(
  type: string,
  upperVertebra: string,
  lowerVertebra: string
) {
  return {
    type,
    upper_vertebra: upperVertebra,
    lower_vertebra: lowerVertebra,
    points: [
      { x: 10, y: 10 },
      { x: 20, y: 10 },
      { x: 10, y: 30 },
      { x: 20, y: 30 },
    ],
  };
}

it('numbers AI Cobb measurements and uses the configured Cobb colors', async () => {
  mockedGetAiMeasurementsResponse.mockResolvedValue({
    imageId: 'image-1',
    imageWidth: 1000,
    imageHeight: 1000,
    measurements: [
      cobbAiMeasurement('Cobb-Auto1', 'T5', 'T12'),
      cobbAiMeasurement('Cobb-Auto2', 'T10', 'L2'),
      cobbAiMeasurement('Cobb-Auto3', 'L1', 'L5'),
    ],
  });
  const result = await runAiMeasurementWorkflow({
    imageId: 'image-1',
    examType: '正位X光片',
    imageNaturalSize: { width: 1000, height: 1000 },
    calibration: { standardDistance: null, standardDistancePoints: [] },
  });
  if (result.status !== 'ready') throw new Error('未返回 AI 测量');
  const capturedMeasurements = result.state.measurements;
  expect(capturedMeasurements.map(measurement => measurement.type)).toEqual([
    'cobb1',
    'cobb2',
    'cobb3',
  ]);
  expect(
    capturedMeasurements.map(measurement => getColorForType(measurement.type))
  ).toEqual(['#3b82f6', '#a855f7', '#ec4899']);
  expect(
    capturedMeasurements.map(measurement => [
      measurement.upperVertebra,
      measurement.lowerVertebra,
    ])
  ).toEqual([
    ['T5', 'T12'],
    ['T10', 'L2'],
    ['L1', 'L5'],
  ]);
});

it('hydrates keypoint layer from the AI measurement response', async () => {
  mockedGetAiMeasurementsResponse.mockResolvedValue({
    imageId: 'image-1',
    imageWidth: 1000,
    imageHeight: 1000,
    measurements: [],
    vertebrae: [
      {
        label: 'T1',
        corners: [
          { x: 10, y: 10 },
          { x: 20, y: 10 },
          { x: 10, y: 30 },
          { x: 20, y: 30 },
        ],
        confidence: 0.9,
        source: AnnotationSource.AI,
      },
    ],
    cfh: null,
  });
  const result = await runAiMeasurementWorkflow({
    imageId: 'image-1',
    examType: '正位X光片',
    imageNaturalSize: { width: 0, height: 0 },
    calibration: { standardDistance: null, standardDistancePoints: [] },
  });
  if (result.status !== 'ready') throw new Error('未返回 AI 测量');
  expect(result.state.imageSize).toEqual({ width: 1000, height: 1000 });
  expect(result.state.vertebraeLayer).toEqual([
    {
      label: 'T1',
      corners: [
        { x: 10, y: 10 },
        { x: 20, y: 10 },
        { x: 10, y: 30 },
        { x: 20, y: 30 },
      ],
      confidence: 0.9,
      source: AnnotationSource.AI,
    },
  ]);
  expect(result.state.keypoints).toEqual(
    expect.arrayContaining([
      expect.objectContaining({ id: 'T1-1', point: { x: 10, y: 10 } }),
    ])
  );
  expect(result.state.showVertebraeLayer).toBe(true);
});

it.each(['左侧曲位', '右侧曲位'])(
  'keeps only Cobb measurements and vertebra corners for %s AI results',
  async examType => {
    const t1Layer = {
      label: 'T1',
      corners: [
        { x: 10, y: 10 },
        { x: 20, y: 10 },
        { x: 10, y: 30 },
        { x: 20, y: 30 },
      ] as [
        { x: number; y: number },
        { x: number; y: number },
        { x: number; y: number },
        { x: number; y: number },
      ],
      confidence: 0.9,
      source: AnnotationSource.AI,
    };
    const poseLayer = {
      label: 'CL',
      corners: [
        { x: 5, y: 5 },
        { x: 5, y: 5 },
        { x: 5, y: 5 },
        { x: 5, y: 5 },
      ] as [
        { x: number; y: number },
        { x: number; y: number },
        { x: number; y: number },
        { x: number; y: number },
      ],
      confidence: 0.8,
      source: AnnotationSource.AI,
    };
    mockedGetAiMeasurementsResponse.mockResolvedValue({
      imageId: 'image-1',
      imageWidth: 1000,
      imageHeight: 1000,
      measurements: [
        cobbAiMeasurement('Cobb-Auto1', 'T1', 'T12'),
        {
          type: 'ca',
          points: [
            { x: 5, y: 5 },
            { x: 25, y: 10 },
          ],
        },
      ],
      vertebrae: [t1Layer, poseLayer],
      cfh: null,
    });
    const result = await runAiMeasurementWorkflow({
      imageId: 'image-1',
      examType,
      imageNaturalSize: { width: 1000, height: 1000 },
      calibration: { standardDistance: null, standardDistancePoints: [] },
    });
    if (result.status !== 'ready') throw new Error('未返回 AI 测量');
    const capturedMeasurements = result.state.measurements;
    expect(capturedMeasurements.map(measurement => measurement.type)).toEqual([
      'cobb1',
    ]);
    expect(result.state.vertebraeLayer).toEqual([t1Layer]);
    expect(result.state.keypoints).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ id: 'T1-1' }),
        expect.objectContaining({ id: 'T1-4' }),
      ])
    );
    expect(result.state.keypoints).not.toEqual(
      expect.arrayContaining([expect.objectContaining({ id: 'CL' })])
    );
  }
);
