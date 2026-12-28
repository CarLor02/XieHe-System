import { act, renderHook, waitFor } from '@testing-library/react';
import { expect, it, jest } from '@jest/globals';
import { AnnotationSource } from '@xiehe/imaging-core/contracts';
import type { AiMeasurementResponse } from '@xiehe/imaging-core/ai';

const predict = jest.fn<() => Promise<AiMeasurementResponse>>();
jest.mock('@/services/imageServices', () => ({
  getImageNavigationIds: async () => [1, 2],
  getAiMeasurementsResponse: () => predict(),
}));
jest.mock('@/services/imageServices/imageFileService', () => ({
  getImageFile: async (id: number) => ({
    id,
    file_uuid: 'fixture-' + id,
    file_type: 'PNG',
    description: '正位X光片',
    status: 'PROCESSED',
    created_at: '2026-11-01T00:00:00Z',
    annotation_version: 1,
    annotation: null,
  }),
}));
const { useImageViewerController } = jest.requireActual<
  typeof import('./useImageViewerController')
>('./useImageViewerController');

const response: AiMeasurementResponse = {
  imageWidth: 800,
  imageHeight: 1600,
  measurements: [],
  vertebrae: ['CL', 'CR', 'IL', 'IR'].map((label, i) => {
    const point = { x: 100 + i * 50, y: 100 + i * 10 };
    return {
      label,
      corners: [point, point, point, point],
      source: AnnotationSource.AI,
      confidence: 0.9,
    };
  }),
};
async function openViewer() {
  const viewer = renderHook(
    (imageId: string) => useImageViewerController({ imageId }),
    { initialProps: 'IMG001' }
  );
  await waitFor(() => expect(viewer.result.current.studyLoading).toBe(false));
  return viewer;
}

it('补全使用响应时的手工点，支持一次撤回和重做，重复补全不再入栈', async () => {
  const { result } = await openViewer();
  expect(result.current.headerProps.isAiFill).toBe(false);
  act(() => result.current.canvasProps.onKeypointAdd('CL', { x: 95, y: 111 }));
  expect(result.current.headerProps.isAiFill).toBe(true);
  let resolve!: (response: AiMeasurementResponse) => void;
  predict.mockImplementationOnce(
    () =>
      new Promise(r => {
        resolve = r;
      })
  );
  let pending!: Promise<void>;
  act(() => {
    pending = result.current.headerProps.onAIMeasure();
  });
  act(() => result.current.canvasProps.onKeypointAdd('CR', { x: 150, y: 117 }));
  const before = result.current.canvasProps;
  expect(before.measurements).toHaveLength(1);
  await act(async () => {
    resolve(response);
    await pending;
  });
  const filled = result.current.canvasProps;
  expect(filled.measurements).toEqual([
    ...before.measurements,
    expect.objectContaining({ type: 'PO' }),
  ]);
  expect(filled.keypoints).toEqual(expect.arrayContaining(before.keypoints));
  expect(result.current.headerProps.aiNotice?.message).toContain('已保留 1 项');
  expect(result.current.headerProps.onUndoAiFill).toBeDefined();
  act(() => result.current.headerProps.onUndoAiFill!());
  expect(result.current.canvasProps.measurements).toEqual(before.measurements);
  expect(result.current.canvasProps.keypoints).toEqual(before.keypoints);
  expect(result.current.headerProps.onUndoAiFill).toBeUndefined();
  act(() => result.current.canvasProps.onRedoAnnotationHistory());
  expect(result.current.canvasProps.measurements).toEqual(filled.measurements);
  predict.mockResolvedValueOnce(response);
  await act(async () => {
    await result.current.headerProps.onAIMeasure();
  });
  expect(result.current.headerProps.aiNotice?.message).toBe('没有可补全的项目');
  act(() => result.current.canvasProps.onUndoAnnotationHistory());
  expect(result.current.canvasProps.keypoints).toEqual(before.keypoints);
});

it('切换影像后丢弃上张图延迟返回的结果', async () => {
  const { result, rerender } = await openViewer();
  let resolve!: (response: AiMeasurementResponse) => void;
  predict.mockImplementationOnce(
    () =>
      new Promise(r => {
        resolve = r;
      })
  );
  let pending!: Promise<void>;
  act(() => {
    pending = result.current.headerProps.onAIMeasure();
  });
  rerender('IMG002');
  await waitFor(() => expect(result.current.studyLoading).toBe(false));
  await act(async () => {
    resolve(response);
    await pending;
  });
  expect(result.current.canvasProps.keypoints).toEqual([]);
  expect(result.current.canvasProps.canUndoAnnotationHistory).toBe(false);
  expect(result.current.headerProps.isAIMeasuring).toBe(false);
});
