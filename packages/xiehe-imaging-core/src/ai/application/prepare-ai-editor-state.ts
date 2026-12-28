import { isBendingExamType } from '../../shared/domain/anatomy';
import type {
  CfhAnnotation,
  ImageSize,
  MeasurementData,
  Point,
  VertebraAnnotation,
} from '../../shared/domain/contracts';
import {
  type KeypointAnnotation,
  vertebraeLayerToKeypoints,
} from '../../keypoints/domain';
import { resolveCobbEndpointPointIds } from '../../measurements/domain';
import type {
  AiMeasurementResponse,
  NormalizeAiMeasurementsOptions,
} from '../domain';
import {
  filterBendingAiVertebraeLayer,
  normalizeAiMeasurements,
} from '../domain';

export interface PreparedAiEditorState {
  measurements: MeasurementData[];
  vertebraeLayer: VertebraAnnotation[];
  keypoints: KeypointAnnotation[];
  cfhAnnotation: CfhAnnotation | null;
  showVertebraeLayer: boolean;
  imageSize: ImageSize | null;
}

function bindAiCobbMeasurements(
  measurements: MeasurementData[],
  keypoints: KeypointAnnotation[],
  examType: string
): MeasurementData[] {
  const keypointsById = new Map(
    keypoints.map(keypoint => [keypoint.id, keypoint.point])
  );

  return measurements.map(measurement => {
    if (!measurement.upperVertebra || !measurement.lowerVertebra) {
      return measurement;
    }

    const endpointIds = resolveCobbEndpointPointIds(measurement, { examType });
    if (!endpointIds) return measurement;

    const [first, second, third, fourth] = endpointIds.map(pointId =>
      keypointsById.get(pointId)
    );
    if (!first || !second || !third || !fourth) return measurement;

    // AI Cobb 已给出确定端椎时，四个端板点就是后续拖动和重算的稳定绑定契约。
    // 保留模型返回的 id、编号和 value，只用检测层坐标建立正式双向绑定。
    return {
      ...measurement,
      points: [first, second, third, fourth],
      keypointSynced: true,
    };
  });
}

/** 将 AI 协议响应归一化为编辑器可用于初测或补全的候选快照。 */
export function prepareAiEditorState(input: {
  response: AiMeasurementResponse;
  examType: string;
  actualImageSize: ImageSize | null;
  resolveTool: NormalizeAiMeasurementsOptions['resolveTool'];
  calculateValue: NormalizeAiMeasurementsOptions['calculateValue'];
  describeType: NormalizeAiMeasurementsOptions['describeType'];
  createId: NormalizeAiMeasurementsOptions['createId'];
}): PreparedAiEditorState {
  const normalized = normalizeAiMeasurements(input);
  const isBendingView = isBendingExamType(input.examType);
  const responseLayer = Array.isArray(input.response.vertebrae)
    ? input.response.vertebrae
    : [];
  const filteredLayer = isBendingView
    ? filterBendingAiVertebraeLayer(responseLayer)
    : responseLayer;
  // 检测层和测量点必须使用同一原图坐标系，才能与用户点位混合计算。
  const { scale } = normalized;
  const scalePoint = (point: Point) => ({
    x: point.x * scale.x,
    y: point.y * scale.y,
  });
  const vertebraeLayer = filteredLayer.map(item => ({
    ...item,
    corners: item.corners.map(scalePoint) as VertebraAnnotation['corners'],
  }));
  const cfh = input.response.cfh;
  const cfhAnnotation =
    isBendingView || !cfh ? null : { ...cfh, center: scalePoint(cfh.center) };
  const keypoints = vertebraeLayerToKeypoints(
    vertebraeLayer,
    input.examType,
    cfhAnnotation
  );

  return {
    measurements: bindAiCobbMeasurements(
      normalized.measurements,
      keypoints,
      input.examType
    ),
    vertebraeLayer,
    keypoints,
    cfhAnnotation,
    showVertebraeLayer: vertebraeLayer.length > 0,
    imageSize: input.actualImageSize ?? normalized.sourceImageSize,
  };
}
