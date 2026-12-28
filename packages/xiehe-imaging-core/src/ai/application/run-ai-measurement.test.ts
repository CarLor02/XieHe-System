import { describe, expect, it, vi } from 'vitest';

import { AnnotationSource } from '../../shared/domain/contracts';
import { runAiMeasurement } from './run-ai-measurement';

const callbacks = {
  resolveTool: () => ({ id: 't1-tilt', category: 'measurement' as const, pointsNeeded: 2 }),
  calculateValue: () => '10°',
  describeType: () => 'T1 Tilt',
  createId: () => 'measurement-1',
};

describe('runAiMeasurement', () => {
  it('reports an empty result when the service omits measurements', async () => {
    const measure = vi.fn().mockResolvedValue({ vertebrae: [] });

    await expect(
      runAiMeasurement({
        imageId: 9,
        examType: '正位X光片',
        actualImageSize: null,
        port: { measure },
        ...callbacks,
      })
    ).resolves.toEqual({ status: 'empty' });
  });

  it('normalizes the service response into an editor state', async () => {
    const measure = vi.fn().mockResolvedValue({
      imageWidth: 100,
      imageHeight: 200,
      measurements: [
        {
          type: 't1-tilt',
          points: [
            { x: 10, y: 20 },
            { x: 30, y: 40 },
          ],
        },
      ],
      vertebrae: [],
    });

    const result = await runAiMeasurement({
      imageId: 9,
      examType: '正位X光片',
      actualImageSize: null,
      port: { measure },
      ...callbacks,
    });

    expect(result).toMatchObject({
      status: 'ready',
      state: {
        imageSize: { width: 100, height: 200 },
        measurements: [{ id: 'measurement-1', value: '10°' }],
      },
    });
  });

  it('scales lateral S1 and CFH to the same image coordinates as the measurements', async () => {
    const left = { x: 10, y: 30 };
    const right = { x: 40, y: 32 };
    const cfh = {
      center: { x: 60, y: 70 },
      confidence: 0.9,
      source: AnnotationSource.AI,
    };
    const measure = vi.fn().mockResolvedValue({
      measurements: [],
      imageWidth: 50,
      imageHeight: 100,
      vertebrae: [
        {
          label: 'S1',
          corners: [left, right, left, right],
          confidence: 0.9,
          source: AnnotationSource.AI,
        },
      ],
      cfh,
    });

    const result = await runAiMeasurement({
      imageId: 12,
      examType: '侧位X光片',
      actualImageSize: { width: 100, height: 100 },
      port: { measure },
      ...callbacks,
    });

    expect(measure).toHaveBeenCalledTimes(1);
    expect(result).toMatchObject({
      status: 'ready',
      state: {
        cfhAnnotation: { ...cfh, center: { x: 120, y: 70 } },
        keypoints: expect.arrayContaining([
          expect.objectContaining({ id: 'S1-1', point: { x: 20, y: 30 } }),
          expect.objectContaining({ id: 'S1-2', point: { x: 80, y: 32 } }),
          expect.objectContaining({ id: 'CFH', point: { x: 120, y: 70 } }),
        ]),
      },
    });
  });
});
