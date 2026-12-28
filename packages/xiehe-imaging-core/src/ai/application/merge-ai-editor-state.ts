import type { AnnotationEditorSnapshot } from '../../editor/domain';
import {
  keypointsToCfhAnnotation,
  keypointsToPersistedLayer,
  sortKeypoints,
  vertebraeLayerToKeypoints,
  type KeypointAnnotation,
} from '../../keypoints/domain';
import {
  createNextBoundCobbMeasurement,
  deriveMissingFixedMeasurementsFromKeypoints,
} from '../../measurement-keypoint-sync/application/usecases';
import {
  backfillMissingBoundKeypoints,
  getAutoDeriveMeasurementKeypointBindingRules,
  hasCobbMeasurementForEndpoints,
  isCobbMeasurement,
  isValidMeasurementDeriveEndpointOrder,
} from '../../measurement-keypoint-sync/domain';
import type { MeasurementValueCalculator } from '../../measurements/application/ports';
import { getAnnotationTypeId } from '../../measurements/domain';
import {
  isKeypointSupportedExamType,
  isLateralExamType,
} from '../../shared/domain/anatomy';
import { getLateralNamedCobbMeasurementRuleByEndpoints } from '../../measurements/domain/manual-tools/lateral';
import {
  AnnotationSource,
  type MeasurementData,
} from '../../shared/domain/contracts';
import type { PreparedAiEditorState } from './prepare-ai-editor-state';

export function hasExistingAnnotations(
  current: AnnotationEditorSnapshot
): boolean {
  return (
    current.measurements.length > 0 ||
    current.keypoints.length > 0 ||
    current.vertebraeLayer.length > 0 ||
    current.cfhAnnotation !== null
  );
}

export type AiEditorMergeResult =
  | { status: 'empty' }
  | { status: 'unchanged' }
  | {
      status: 'applied';
      snapshot: AnnotationEditorSnapshot;
      addedMeasurements: number;
      addedKeypoints: number;
      message: string;
    };

/** 兼容只返回固定测量的旧模型。仅通过当前体位的明确绑定恢复缺失点。 */
function predictionKeypoints(
  prepared: PreparedAiEditorState,
  examType: string
) {
  if (prepared.keypoints.length) return prepared.keypoints;
  const types = new Set(
    getAutoDeriveMeasurementKeypointBindingRules(examType).map(
      rule => rule.typeId
    )
  );
  const fixed = prepared.measurements.filter(item =>
    types.has(getAnnotationTypeId(item.type))
  );
  return backfillMissingBoundKeypoints([], fixed).map(point => ({
    ...point,
    source: AnnotationSource.AI,
  }));
}

function mergeKeypoints(
  current: AnnotationEditorSnapshot,
  predicted: KeypointAnnotation[],
  examType: string
) {
  // 旧测量可能只持有点坐标。先用已有测量恢复其绑定，避免新检测层反过来改写旧测量。
  const byId = new Map(current.keypoints.map(point => [point.id, point]));
  for (const point of vertebraeLayerToKeypoints(
    current.vertebraeLayer,
    examType,
    current.cfhAnnotation
  )) {
    if (!byId.has(point.id)) byId.set(point.id, point);
  }
  const recovered = backfillMissingBoundKeypoints(
    [...byId.values()],
    current.measurements
  );
  for (const point of recovered) byId.set(point.id, point);
  const hasSingle = byId.has('CFH');
  const hasBilateral = byId.has('FH-1') || byId.has('FH-2');
  const ambiguousHead =
    !hasSingle &&
    !hasBilateral &&
    predicted.some(p => p.id === 'CFH') &&
    predicted.some(p => p.id === 'FH-1' || p.id === 'FH-2');
  for (const point of predicted) {
    if (byId.has(point.id)) continue;
    // 单、双股骨头是互斥的标注方式，不能因补全切换已有测量的依赖。
    if (point.id === 'CFH' && (hasBilateral || ambiguousHead)) continue;
    if (
      (point.id === 'FH-1' || point.id === 'FH-2') &&
      (hasSingle || ambiguousHead)
    )
      continue;
    byId.set(point.id, point);
  }
  return {
    keypoints: sortKeypoints([...byId.values()]),
    addedKeypoints: byId.size - recovered.length,
  };
}

function cobbEndpoints(measurement: MeasurementData) {
  const upperVertebra = measurement.upperVertebra?.trim().toUpperCase();
  const lowerVertebra = measurement.lowerVertebra?.trim().toUpperCase();
  if (!upperVertebra || !lowerVertebra) return null;
  if (!isValidMeasurementDeriveEndpointOrder(upperVertebra, lowerVertebra))
    return null;
  return { upperVertebra, lowerVertebra };
}

/** 初测保留模型结果；补全只追加由最终关键点确定的测量，不覆盖已有测量和手动绑定。 */
export function mergeAiEditorState({
  current,
  prepared,
  examType,
  calculator,
}: {
  current: AnnotationEditorSnapshot;
  prepared: PreparedAiEditorState;
  examType: string;
  calculator: MeasurementValueCalculator;
}): AiEditorMergeResult {
  if (!prepared.measurements.length && !prepared.keypoints.length)
    return { status: 'empty' };

  const filling = hasExistingAnnotations(current);
  if (filling && !isKeypointSupportedExamType(examType))
    return { status: 'unchanged' };
  const { keypoints, addedKeypoints } = filling
    ? mergeKeypoints(current, predictionKeypoints(prepared, examType), examType)
    : {
        keypoints: prepared.keypoints,
        addedKeypoints: prepared.keypoints.length,
      };
  const context = {
    keypoints,
    examType,
    calculator,
    calculationContext: {
      examType,
      imageNaturalSize: prepared.imageSize,
      standardDistance: current.standardDistance,
      standardDistancePoints: current.standardDistancePoints,
    },
  };
  let measurements = prepared.measurements;
  if (filling) {
    measurements = deriveMissingFixedMeasurementsFromKeypoints({
      ...context,
      previousMeasurements: current.measurements,
    });
    // 无端椎的手绘 Cobb 无法可靠去重。其余候选只采纳端椎，角度和编号都重新计算。
    const ambiguous = current.measurements.some(
      item => isCobbMeasurement(item) && !cobbEndpoints(item)
    );
    if (!ambiguous) {
      for (const candidate of prepared.measurements.filter(isCobbMeasurement)) {
        const endpoints = cobbEndpoints(candidate);
        if (
          !endpoints ||
          (isLateralExamType(examType) &&
            getLateralNamedCobbMeasurementRuleByEndpoints(
              endpoints.upperVertebra,
              endpoints.lowerVertebra
            )) ||
          hasCobbMeasurementForEndpoints(
            measurements,
            endpoints.upperVertebra,
            endpoints.lowerVertebra
          )
        )
          continue;
        const cobb = createNextBoundCobbMeasurement({
          ...context,
          ...endpoints,
          existingMeasurements: measurements,
        });
        if (cobb) measurements = [...measurements, cobb];
      }
    }
  }
  const added = measurements.slice(current.measurements.length);
  if (!added.length && !addedKeypoints) return { status: 'unchanged' };
  const preserved = current.measurements.length
    ? `已保留 ${current.measurements.length} 项`
    : '已保留原有点位';
  const addedLabel = added.length
    ? `${added.length} 项测量`
    : `${addedKeypoints} 个关键点`;
  return {
    status: 'applied',
    message: filling
      ? `${preserved}，AI 新增 ${addedLabel}`
      : `AI 已加载 ${addedLabel}`,
    addedMeasurements: added.length,
    addedKeypoints,
    snapshot: {
      ...current,
      measurements,
      keypoints,
      vertebraeLayer: filling
        ? keypointsToPersistedLayer(keypoints)
        : prepared.vertebraeLayer,
      cfhAnnotation: filling
        ? keypointsToCfhAnnotation(keypoints)
        : prepared.cfhAnnotation,
      aiMeasurementIds: [
        ...current.aiMeasurementIds,
        ...added.map(item => item.id),
      ],
    },
  };
}
