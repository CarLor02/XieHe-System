import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type {
  ImageSize,
  VertebraAnnotation,
} from '@xiehe/imaging-core/contracts';
import { mergeAiEditorState } from '@xiehe/imaging-core/ai';
import { formatAiMeasurementSummary } from '@xiehe/imaging-catalog/annotations';
import {
  areAnnotationEditorSnapshotsEqual,
  type AnnotationEditorSnapshot,
} from '@xiehe/imaging-core/editor';
import { saveMeasurements } from '@/app/imaging/features/image-viewer/features/measurements/application/usecases/saveMeasurementsUseCase';
import { measurementValueCalculator } from '@/app/imaging/features/image-viewer/features/measurements/application/usecases/calculateMeasurementValue';
import { runAiMeasurementWorkflow } from '@/app/imaging/features/image-viewer/features/ai-measurement';
import { createLogger } from '@/lib/logger';

const logger = createLogger(
  'app.imaging.features.image.viewer.features.study.header'
);

interface UseStudyHeaderActionsOptions {
  imageId: string;
  examType: string;
  reloadToken: number;
  drawing: boolean;
  annotationVersion: number;
  setAnnotationVersion: (version: number) => void;
  imageNaturalSize: ImageSize | null;
  setImageNaturalSize: (imageSize: ImageSize) => void;
  snapshot: AnnotationEditorSnapshot;
  applyAiSnapshot: (snapshot: AnnotationEditorSnapshot) => void;
  reportText: string;
  activeVertebraeLayer: VertebraAnnotation[];
  setShowVertebraeLayer: (isVisible: boolean) => void;
  setSaveMessage: (message: string) => void;
  onAnnotationConflict?: (message: string) => void;
}

interface AiNotice {
  message: string;
  error?: boolean;
  applied?: AnnotationEditorSnapshot;
}

export function useStudyHeaderActions(options: UseStudyHeaderActionsOptions) {
  const {
    imageId,
    examType,
    reloadToken,
    snapshot,
    imageNaturalSize,
    setSaveMessage,
  } = options;
  const [isSaving, setIsSaving] = useState(false);
  const session = useMemo(
    () => ({ imageId, examType, reloadToken }),
    [imageId, examType, reloadToken]
  );
  const [pending, setPending] = useState<typeof session | null>(null);
  const [notice, setNotice] = useState<
    (AiNotice & { session: typeof session }) | null
  >(null);
  const latest = useRef<{
    session: typeof session;
    options: UseStudyHeaderActionsOptions;
  } | null>(null);
  useLayoutEffect(() => {
    latest.current = { session, options };
    return () => {
      latest.current = null;
    };
  });
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(timer);
  }, [notice]);

  const handleAIMeasurement = async () => {
    if (pending === session || isSaving || options.drawing) return;
    setPending(session);
    setNotice(null);
    setSaveMessage('');
    try {
      const result = await runAiMeasurementWorkflow({
        imageId,
        examType,
        imageNaturalSize,
        calibration: snapshot,
      });
      // 等待期间仍可标注。只向同一次影像加载的最新草稿合并，历史也从这一刻开始。
      if (latest.current?.session !== session) return;
      const editor = latest.current.options;
      if (editor.drawing) {
        setNotice({
          session,
          message: '已保留正在绘制的点，请完成绘制后重试',
          error: true,
        });
        return;
      }
      const current = editor.snapshot;
      const merged =
        result.status === 'ready'
          ? mergeAiEditorState({
              current,
              prepared: result.state,
              examType,
              calculator: measurementValueCalculator,
            })
          : result;
      if (merged.status === 'empty') {
        setNotice({
          session,
          message: 'AI 未返回有效数据，已保留当前标注',
          error: true,
        });
        return;
      }
      if (merged.status === 'unchanged') {
        setNotice({ session, message: '没有可补全的项目' });
        return;
      }
      if (
        result.status === 'ready' &&
        result.state.imageSize &&
        (!editor.imageNaturalSize?.width || !editor.imageNaturalSize.height)
      ) {
        editor.setImageNaturalSize(result.state.imageSize);
      }
      const filling = merged.mode === 'fill';
      editor.applyAiSnapshot(merged.snapshot);
      if (!filling && merged.snapshot.vertebraeLayer.length)
        editor.setShowVertebraeLayer(true);
      setNotice({
        session,
        message: formatAiMeasurementSummary(merged),
        applied: filling ? merged.snapshot : undefined,
      });
    } catch (error) {
      if (latest.current?.session !== session) return;
      logger.error('AI测量失败:', error);
      setNotice({
        session,
        message: 'AI 测量失败，已保留当前标注',
        error: true,
      });
    } finally {
      if (latest.current?.session === session) setPending(null);
    }
  };

  const handleSaveMeasurements = () => {
    setNotice(null);
    void saveMeasurements(
      imageId,
      options.annotationVersion,
      options.setAnnotationVersion,
      imageNaturalSize,
      snapshot.standardDistance,
      snapshot.standardDistancePoints,
      snapshot.pointBindings,
      snapshot.measurements,
      options.reportText,
      setIsSaving,
      setSaveMessage,
      options.activeVertebraeLayer,
      snapshot.cfhAnnotation,
      options.onAnnotationConflict
    );
  };

  // 继续编辑后，普通撤回的目标已改变，不能再提示用户可以直接撤回补全。
  const aiNotice =
    notice?.session === session &&
    (!notice.applied ||
      areAnnotationEditorSnapshotsEqual(notice.applied, snapshot))
      ? notice
      : null;
  return {
    isSaving,
    isAIMeasuring: pending === session,
    drawing: options.drawing,
    aiNotice,
    handleAIMeasurement,
    handleSaveMeasurements,
  };
}
