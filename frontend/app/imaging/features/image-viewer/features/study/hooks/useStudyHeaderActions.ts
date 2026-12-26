import {
  Dispatch,
  MutableRefObject,
  SetStateAction,
  useCallback,
  useState,
} from 'react';
import {
  CfhAnnotation,
  ImageSize,
  MeasurementData,
  Point,
  VertebraAnnotation,
} from '@xiehe/imaging-core/contracts';
import type { ImageData } from '@xiehe/imaging-core/editor';
import { AnnotationBindings } from '@xiehe/imaging-core/bindings';
import { saveMeasurements } from '@/app/imaging/features/image-viewer/features/measurements/application/usecases/saveMeasurementsUseCase';
import { runAiMeasurementWorkflow } from '@/app/imaging/features/image-viewer/features/ai-measurement';
import { KeypointAnnotation } from '@xiehe/imaging-core/keypoints';

interface UseStudyHeaderActionsOptions {
  imageId: string;
  imageData: ImageData;
  annotationVersion: number;
  setAnnotationVersion: (version: number) => void;
  imageNaturalSize: ImageSize | null;
  setImageNaturalSize: (imageSize: ImageSize) => void;
  standardDistance: number | null;
  standardDistancePoints: Point[];
  pointBindings: AnnotationBindings;
  setPointBindings: (bindings: AnnotationBindings) => void;
  measurements: MeasurementData[];
  setMeasurements: Dispatch<SetStateAction<MeasurementData[]>>;
  reportText: string;
  activeVertebraeLayer: VertebraAnnotation[];
  cfhAnnotation: CfhAnnotation | null;
  setVertebraeLayer: Dispatch<SetStateAction<VertebraAnnotation[]>>;
  setKeypoints: Dispatch<SetStateAction<KeypointAnnotation[]>>;
  setShowVertebraeLayer: (isVisible: boolean) => void;
  setCfhAnnotation: Dispatch<SetStateAction<CfhAnnotation | null>>;
  aiMeasurementIdsRef: MutableRefObject<Set<string>>;
  setSaveMessage: (message: string) => void;
  onAnnotationConflict?: (message: string) => void;
}

export function useStudyHeaderActions({
  imageId,
  imageData,
  annotationVersion,
  setAnnotationVersion,
  imageNaturalSize,
  setImageNaturalSize,
  standardDistance,
  standardDistancePoints,
  pointBindings,
  setPointBindings,
  measurements,
  setMeasurements,
  reportText,
  activeVertebraeLayer,
  cfhAnnotation,
  setVertebraeLayer,
  setKeypoints,
  setShowVertebraeLayer,
  setCfhAnnotation,
  aiMeasurementIdsRef,
  setSaveMessage,
  onAnnotationConflict,
}: UseStudyHeaderActionsOptions) {
  const [isSaving, setIsSaving] = useState(false);
  const [isAIMeasuring, setIsAIMeasuring] = useState(false);

  const handleAIMeasurement = useCallback(() => {
    void runAiMeasurementWorkflow({
      imageId,
      imageData,
      imageNaturalSize,
      setImageNaturalSize,
      setMeasurements,
      setPointBindings,
      setSaveMessage,
      setIsAIMeasuring,
      setVertebraeLayer,
      setKeypoints,
      setShowVertebraeLayer,
      setCfhAnnotation,
      aiMeasurementIdsRef,
    });
  }, [
    aiMeasurementIdsRef,
    imageData,
    imageId,
    imageNaturalSize,
    setCfhAnnotation,
    setImageNaturalSize,
    setKeypoints,
    setMeasurements,
    setPointBindings,
    setSaveMessage,
    setShowVertebraeLayer,
    setVertebraeLayer,
  ]);

  const handleSaveMeasurements = useCallback(() => {
    void saveMeasurements(
      imageId,
      annotationVersion,
      setAnnotationVersion,
      imageNaturalSize,
      standardDistance,
      standardDistancePoints,
      pointBindings,
      measurements,
      reportText,
      setIsSaving,
      setSaveMessage,
      activeVertebraeLayer,
      cfhAnnotation,
      onAnnotationConflict
    );
  }, [
    activeVertebraeLayer,
    cfhAnnotation,
    imageId,
    imageNaturalSize,
    measurements,
    pointBindings,
    reportText,
    setSaveMessage,
    standardDistance,
    standardDistancePoints,
    annotationVersion,
    onAnnotationConflict,
    setAnnotationVersion,
  ]);

  return {
    isSaving,
    isAIMeasuring,
    handleAIMeasurement,
    handleSaveMeasurements,
  };
}
