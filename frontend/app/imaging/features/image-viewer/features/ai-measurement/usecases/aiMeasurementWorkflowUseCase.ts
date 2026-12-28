import { getAiMeasurementsResponse } from '@/services/imageServices';
import {
  getAnnotationConfig,
  getDescriptionForType,
} from '@xiehe/imaging-catalog/annotations';
import { calculateMeasurementValue } from '@/app/imaging/features/image-viewer/features/measurements/application/usecases/calculateMeasurementValue';
import { runAiMeasurement } from '@xiehe/imaging-core/ai';
import type { ImageSize } from '@xiehe/imaging-core/contracts';
import type { AnnotationEditorSnapshot } from '@xiehe/imaging-core/editor';

function resolveImageSize(size: ImageSize | null): ImageSize | null {
  // 影像尚未加载时查看器尺寸为 0，不能将模型点位缩放至原点。
  if (size && size.width > 0 && size.height > 0) return size;
  const image = document.querySelector<HTMLImageElement>(
    '[data-image-canvas] img'
  );
  return image && image.naturalWidth > 0 && image.naturalHeight > 0
    ? { width: image.naturalWidth, height: image.naturalHeight }
    : null;
}

export function runAiMeasurementWorkflow({
  imageId,
  examType,
  imageNaturalSize,
  calibration,
}: {
  imageId: string;
  examType: string;
  imageNaturalSize: ImageSize | null;
  calibration: Pick<
    AnnotationEditorSnapshot,
    'standardDistance' | 'standardDistancePoints'
  >;
}) {
  const actualImageSize = resolveImageSize(imageNaturalSize);
  const calculationContext = {
    examType,
    standardDistance: calibration.standardDistance,
    standardDistancePoints: calibration.standardDistancePoints,
    imageNaturalSize: actualImageSize,
  };
  return runAiMeasurement({
    imageId,
    examType,
    actualImageSize,
    port: { measure: getAiMeasurementsResponse },
    resolveTool: type => {
      const tool = getAnnotationConfig(type);
      if (!tool) return null;
      return {
        id: tool.id,
        category: tool.category === 'measurement' ? 'measurement' : 'support',
        pointsNeeded: tool.pointsNeeded,
      };
    },
    calculateValue: (type, points) =>
      calculateMeasurementValue(type, points, calculationContext),
    describeType: getDescriptionForType,
    createId: () =>
      Date.now().toString() + Math.random().toString(36).substring(2, 11),
  });
}
