import { useEffect, useState } from 'react';
import { router, useNavigation } from 'expo-router';
import { usePreventRemove } from 'expo-router/react-navigation';
import { StatusBar } from 'expo-status-bar';
import { BasicMode } from '@xiehe/imaging-core/editor';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Icon } from '@/shared/ui';
import type { ImageEditorGateway } from '@/features/image-editor/application/ports';
import { useImageEditor } from '@/features/image-editor/application/useImageEditor';
import { EditorCanvas } from './EditorCanvas';
import { EditorButton } from './EditorButton';
import { EditorConfirmDialog } from './EditorConfirmDialog';
import { EditorToolSheet } from './EditorToolSheet';
import { EditorAnalysisOverlay } from './EditorAnalysisOverlay';
import { MeasurementPanel } from './MeasurementPanel';
import { getEditorHeaderText } from './editorHeaderText';
import { editorColors as c, editorStyles as s } from './editorTheme';

type Confirmation = 'clear' | 'delete' | 'reload' | 'leave' | null;

export function ImageEditorScreen({
  imageId,
  gateway,
}: {
  imageId: number;
  gateway: ImageEditorGateway;
}) {
  const { session, state, readouts } = useImageEditor(imageId, gateway);
  const insets = useSafeAreaInsets();
  const navigation = useNavigation();
  const [toolsOpen, setToolsOpen] = useState(false);
  const [toolMode, setToolMode] = useState(BasicMode.Move);
  const [measurementsOpen, setMeasurementsOpen] = useState(false);
  const [showLabels, setShowLabels] = useState(true);
  const [showKeypoints, setShowKeypoints] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [resetToken, setResetToken] = useState(0);
  const [confirmation, setConfirmation] = useState<Confirmation>(null);
  const [pendingLeave, setPendingLeave] = useState<(() => void) | null>(null);
  const [allowLeave, setAllowLeave] = useState(false);
  const hasDraft = state.dirty || !!state.drawing || state.dragging;
  usePreventRemove(
    !allowLeave && (hasDraft || state.saving || !!state.working),
    ({ data }) => {
      if (state.saving || state.working) return;
      setPendingLeave(() => () => navigation.dispatch(data.action));
      setConfirmation('leave');
    }
  );
  useEffect(() => {
    if (allowLeave && pendingLeave) pendingLeave();
  }, [allowLeave, pendingLeave]);
  const goBack = () =>
    router.canGoBack() ? router.back() : router.replace('/images');
  const leave = () => {
    if (state.saving || state.working) return;
    if (hasDraft) {
      setPendingLeave(() => goBack);
      setConfirmation('leave');
    } else goBack();
  };
  const reload = () => {
    if (hasDraft) setConfirmation('reload');
    else {
      setResetToken(t => t + 1);
      void session.load();
    }
  };
  const confirm = () => {
    if (confirmation === 'clear') session.clear();
    if (confirmation === 'delete') session.deleteSelected();
    if (confirmation === 'reload') {
      setResetToken(t => t + 1);
      void session.load();
    }
    if (confirmation === 'leave') setAllowLeave(true);
    setConfirmation(null);
  };
  const header = getEditorHeaderText(state.image);
  const blocked = !session.editable || !!state.drawing || state.dragging;
  const confirmations = {
    clear: {
      title: '清除全部标注？',
      description:
        '将清除当前草稿中的测量、关键点和绑定，保留标尺与报告。保存后才会更新服务器，也可以通过撤销恢复。',
      confirmLabel: '清除标注',
      danger: true,
    },
    delete: {
      title: '删除选中的测量？',
      description:
        '将处理关联测量和独占关键点；删除后可撤销，保存后才写入服务器。',
      confirmLabel: '删除测量',
      danger: true,
    },
    reload: {
      title: '重新读取服务器标注？',
      description: '当前未保存的修改将被丢弃，读取服务器最新影像、点位和版本。',
      confirmLabel: '重新读取',
      danger: true,
    },
    leave: {
      title: '放弃未保存的修改？',
      description:
        '本次点位修改还没有保存到服务器。可以取消返回编辑，或放弃修改离开。',
      confirmLabel: '放弃并离开',
      danger: true,
    },
  };
  return (
    <View
      style={[
        styles.screen,
        { paddingTop: insets.top, paddingBottom: insets.bottom },
      ]}
    >
      <StatusBar style="light" />
      <View style={styles.header}>
        <View style={styles.headerRow}>
          <EditorButton
            compact
            icon="arrow-back"
            label="返回"
            onPress={leave}
            disabled={state.saving || !!state.working}
          />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text
              accessibilityRole="header"
              numberOfLines={2}
              style={styles.title}
            >
              {header.title}
            </Text>
            <Text numberOfLines={2} style={styles.subtitle}>
              {header.summary}
            </Text>
          </View>
          <EditorButton
            label={state.saving ? '保存中' : '保存'}
            primary
            onPress={() => void session.save()}
            disabled={blocked}
          />
        </View>
      </View>
      {state.status === 'loading' ? (
        <View style={styles.center}>
          <ActivityIndicator color={c.blueLight} />
          <Text style={s.muted}>正在读取影像和标注…</Text>
        </View>
      ) : state.status === 'error' ? (
        <View style={styles.center}>
          <Icon name="cloud-offline-outline" color={c.danger} size={34} />
          <Text style={styles.error}>{state.error}</Text>
          <EditorButton
            label="重新读取"
            icon="reload"
            onPress={() => void session.load()}
          />
        </View>
      ) : (
        <>
          <EditorCanvas
            key={`${imageId}-${state.preview?.uri}-${resetToken}`}
            session={session}
            readouts={readouts}
            showLabels={showLabels}
            showKeypoints={showKeypoints}
            controls={
              <>
                <EditorButton
                  compact
                  showCompactLabel
                  label={session.aiActionLabel}
                  icon="sparkles-outline"
                  onPress={() => void session.analyze()}
                  disabled={!session.canAnalyze}
                />
                <EditorButton
                  compact
                  label={showLabels ? '隐藏参数标签' : '显示参数标签'}
                  icon={showLabels ? 'eye-outline' : 'eye-off-outline'}
                  active={showLabels}
                  onPress={() => setShowLabels(v => !v)}
                />
                <EditorButton
                  compact
                  label="测量数据面板"
                  icon="list-outline"
                  active={measurementsOpen}
                  onPress={() => setMeasurementsOpen(true)}
                />
                <EditorButton
                  compact
                  label="测量工具"
                  icon="construct-outline"
                  onPress={() => setToolsOpen(true)}
                  disabled={!session.editable}
                />
                {!!session.snapshot?.keypoints.length && (
                  <EditorButton
                    compact
                    label={showKeypoints ? '隐藏关键点' : '显示关键点'}
                    icon="locate-outline"
                    active={showKeypoints || state.tool === 'keypoint'}
                    onPress={() => setShowKeypoints(v => !v)}
                  />
                )}
                <EditorButton
                  compact
                  label={fullscreen ? '退出全屏' : '全屏查看'}
                  icon={fullscreen ? 'contract-outline' : 'expand-outline'}
                  active={fullscreen}
                  onPress={() => setFullscreen(v => !v)}
                />
                <EditorButton
                  compact
                  label="重置视图"
                  icon="refresh-outline"
                  onPress={() => setResetToken(t => t + 1)}
                />
              </>
            }
          />
          {!!state.error && (
            <View style={styles.banner}>
              <Icon name="alert-circle-outline" color={c.danger} size={18} />
              <Text style={styles.bannerText}>{state.error}</Text>
              <EditorButton
                compact
                label="重新读取影像"
                icon="reload"
                onPress={reload}
                disabled={state.saving || !!state.working}
              />
            </View>
          )}
          {!!state.message && !state.error && (
            <View style={styles.message}>
              <Icon
                name="checkmark-circle-outline"
                color={c.success}
                size={15}
              />
              <Text accessibilityLiveRegion="polite" style={styles.messageText}>
                {typeof state.message === 'string'
                  ? state.message
                  : state.message.text}
              </Text>
              {typeof state.message !== 'string' &&
                state.message.action === 'undo-ai-fill' && (
                  <EditorButton
                    label="撤回补全"
                    onPress={() => session.undo()}
                    disabled={
                      !session.editable || state.dragging || !!state.drawing
                    }
                  />
                )}
            </View>
          )}
          {!fullscreen && (
            <View style={styles.hint}>
              <Text numberOfLines={2} style={styles.hintText}>
                {session.hint}
              </Text>
              {state.drawing && (
                <View style={s.row}>
                  {state.tool === 'polygon' &&
                    state.drawing.points.length >= 3 && (
                      <EditorButton
                        label="完成多边形"
                        onPress={() => session.finishDrawing()}
                      />
                    )}
                  <EditorButton
                    label="取消绘图"
                    onPress={() => session.cancelDrawing()}
                  />
                </View>
              )}
            </View>
          )}
          {!fullscreen && (
            <View style={styles.footer}>
              <EditorButton
                compact
                label="移动与编辑"
                icon="hand-left-outline"
                active={state.tool === 'hand'}
                disabled={!session.editable}
                onPress={() => session.chooseTool('hand')}
              />
              <View style={s.row}>
                <EditorButton
                  compact
                  label="撤销"
                  icon="arrow-undo-outline"
                  disabled={
                    !session.editable ||
                    (!state.history?.past.length && !state.drawing)
                  }
                  onPress={() =>
                    state.drawing ? session.cancelDrawing() : session.undo()
                  }
                />
                <EditorButton
                  compact
                  label="重做"
                  icon="arrow-redo-outline"
                  disabled={blocked || !state.history?.future.length}
                  onPress={() => session.redo()}
                />
                <EditorButton
                  compact
                  label="清除全部标注"
                  icon="trash-outline"
                  danger
                  disabled={
                    !session.editable ||
                    (!session.snapshot?.measurements.length &&
                      !session.snapshot?.keypoints.length)
                  }
                  onPress={() => setConfirmation('clear')}
                />
              </View>
            </View>
          )}
          {measurementsOpen && (
            <MeasurementPanel
              readouts={readouts}
              disabled={state.saving || !session.editable}
              onUpdateCobbEndpoint={(id, field, vertebra) =>
                session.updateCobbEndpoint(id, field, vertebra)
              }
              onSelect={id => {
                session.cancelDrawing();
                session.select({ kind: 'whole', measurementId: id });
              }}
              onDelete={() => {
                setMeasurementsOpen(false);
                setConfirmation('delete');
              }}
              onClose={() => setMeasurementsOpen(false)}
            />
          )}
          {toolsOpen && (
            <EditorToolSheet
              key={`${imageId}-${state.annotationVersion}-${toolsOpen}`}
              session={session}
              state={state}
              open={toolsOpen}
              basicMode={toolMode}
              onBasicModeChange={setToolMode}
              onClose={() => setToolsOpen(false)}
            />
          )}
        </>
      )}
      {state.working === 'ai' && (
        <EditorAnalysisOverlay label={session.aiActionLabel} />
      )}
      {confirmation && (
        <EditorConfirmDialog
          {...confirmations[confirmation]}
          onCancel={() => setConfirmation(null)}
          onConfirm={confirm}
        />
      )}
    </View>
  );
}
const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: c.surface },
  header: {
    backgroundColor: c.surface,
    paddingHorizontal: 12,
    paddingTop: 10,
    paddingBottom: 12,
    borderBottomWidth: 1,
    borderColor: c.border,
  },
  headerRow: { ...s.row, gap: 8 },
  title: { color: c.text, fontSize: 17, lineHeight: 22, fontWeight: '700' },
  subtitle: { color: c.muted, fontSize: 11, lineHeight: 16, marginTop: 3 },
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 28,
    gap: 20,
  },
  error: { color: c.danger, fontSize: 13, lineHeight: 21, textAlign: 'center' },
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#361C24',
    paddingLeft: 12,
    paddingRight: 8,
    gap: 8,
  },
  bannerText: {
    flex: 1,
    color: '#FCA5A5',
    fontSize: 11,
    lineHeight: 17,
    paddingVertical: 8,
  },
  message: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 7,
    paddingHorizontal: 14,
    paddingVertical: 9,
    backgroundColor: '#102A24',
  },
  messageText: { color: c.success, fontSize: 11, flex: 1 },
  hint: {
    ...s.between,
    paddingHorizontal: 14,
    paddingVertical: 10,
    backgroundColor: c.surface,
    borderTopWidth: 1,
    borderColor: '#1F2937',
  },
  hintText: { color: c.muted, fontSize: 11, lineHeight: 16, flex: 1 },
  footer: {
    ...s.between,
    backgroundColor: c.surface,
    borderTopWidth: 1,
    borderColor: c.border,
    paddingHorizontal: 10,
    paddingVertical: 9,
  },
});
