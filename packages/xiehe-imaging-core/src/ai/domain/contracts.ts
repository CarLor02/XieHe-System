import type {
  CfhAnnotation,
  ImageSize,
  MeasurementData,
  Point,
  VertebraAnnotation,
} from '../../shared/domain/contracts';

export interface AiPoint {
  x: number;
  y: number;
}

export interface AiMeasurementInput {
  type: string;
  points: AiPoint[];
  value?: string | null;
  /**
   * 历史 AI 协议字段。正位 Cobb 的 angle 符号可能与已核对的 value 相反，
   * 编辑器展示和持久化必须继续以 value 为准。
   */
  angle?: number | null;
  upper_vertebra?: string | null;
  lower_vertebra?: string | null;
  apex_vertebra?: string | null;
}

export interface AiMeasurementResponse extends Partial<ImageSize> {
  imageId?: string;
  imageWidth?: number;
  imageHeight?: number;
  image_width?: number;
  image_height?: number;
  measurements?: AiMeasurementInput[];
  vertebrae?: VertebraAnnotation[];
  cfh?: CfhAnnotation | null;
}

export interface AiToolCapability {
  id: string;
  category: 'measurement' | 'keypoint' | 'support';
  pointsNeeded: number;
}

export interface NormalizeAiMeasurementsOptions {
  response: AiMeasurementResponse;
  examType: string;
  actualImageSize: ImageSize | null;
  resolveTool: (type: string) => AiToolCapability | null;
  calculateValue: (type: string, points: Point[]) => string;
  describeType: (type: string) => string;
  createId: (measurement: AiMeasurementInput, index: number) => string;
}

export interface NormalizedAiMeasurements {
  measurements: MeasurementData[];
  sourceImageSize: ImageSize | null;
  scale: { x: number; y: number };
}
