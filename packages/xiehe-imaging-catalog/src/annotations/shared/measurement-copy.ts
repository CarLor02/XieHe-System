import type { AiEditorMergeResult } from '@xiehe/imaging-core/ai';
import type { MeasurementData } from '@xiehe/imaging-core/contracts';
import {
  getAuxiliaryMeasurementValueTagName,
  getDisplayName,
  usesAuxiliaryMeasurementValueTag,
} from './annotation-metadata';

/** 与渲染平台无关的测量标签文本。 */
export function formatMeasurementText(measurement: MeasurementData): string {
  const labelName = usesAuxiliaryMeasurementValueTag(measurement.type)
    ? getAuxiliaryMeasurementValueTagName(measurement)
    : getDisplayName(measurement.type);
  return `${labelName}: ${measurement.value}`;
}

export function formatAiMeasurementSummary(
  result: Extract<AiEditorMergeResult, { status: 'applied' }>
): string {
  const added = result.addedMeasurements
    ? `${result.addedMeasurements} 项测量`
    : `${result.addedKeypoints} 个关键点`;
  if (result.mode === 'initial') return `AI 已加载 ${added}`;
  const previous =
    result.snapshot.measurements.length - result.addedMeasurements;
  const preserved = previous ? `已保留 ${previous} 项` : '已保留原有点位';
  return `${preserved}，AI 新增 ${added}`;
}
