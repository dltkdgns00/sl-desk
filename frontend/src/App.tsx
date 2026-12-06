import { useQuery, useQueryClient } from '@tanstack/react-query';
import { fetchSessionStatus } from './api/client';
import { AIQuotaCard } from './components/center-ai-memo/AIQuotaCard';
import { QuickMemoCard } from './components/center-ai-memo/QuickMemoCard';
import { LandscapeShell } from './components/layout/LandscapeShell';
import { MonitorSwitchCard } from './components/left-deck/MonitorSwitchCard';
import { RoomLightCard } from './components/left-deck/RoomLightCard';
import { WindowsPowerCard } from './components/left-deck/WindowsPowerCard';
import { PinGate } from './components/PinGate';
import { ClockScheduleCard } from './components/right-homelab/ClockScheduleCard';
import { NodeMatrixCard } from './components/right-homelab/NodeMatrixCard';
import { AICalibrateSheet } from './components/sheets/AICalibrateSheet';
import { MemoComposerSheet } from './components/sheets/MemoComposerSheet';
import { MemoListSheet } from './components/sheets/MemoListSheet';
import { NodeDetailSheet } from './components/sheets/NodeDetailSheet';
import { ScheduleSheet } from './components/sheets/ScheduleSheet';
import { useDashboardQuery } from './hooks/useDashboardQuery';
import { useWakeLock } from './hooks/useWakeLock';

export function App() {
  const queryClient = useQueryClient();

  const sessionQuery = useQuery({
    queryKey: ['auth', 'session'],
    queryFn: fetchSessionStatus,
    retry: 1,
    staleTime: 60_000,
  });

  const isUnlocked = sessionQuery.data ? sessionQuery.data.authenticated : true;
  const needPin = Boolean(sessionQuery.data?.pinRequired && !sessionQuery.data.authenticated);

  useWakeLock(!needPin);
  const { data: snapshot } = useDashboardQuery(!needPin && isUnlocked);
  const windowsNodeName = snapshot?.nodes?.find((n) => n.id === 'windows')?.name;

  if (needPin) {
    return (
      <PinGate
        onAuthenticated={() => {
          void queryClient.invalidateQueries({ queryKey: ['auth', 'session'] });
        }}
      />
    );
  }

  return (
    <>
      <LandscapeShell
        left={
          <>
            <MonitorSwitchCard monitor={snapshot?.monitor} />
            <RoomLightCard roomLight={snapshot?.roomLight} />
            <WindowsPowerCard windowsPower={snapshot?.windowsPower} pcName={windowsNodeName} />
          </>
        }
        center={
          <>
            <AIQuotaCard providers={snapshot?.aiUsage} />
            <QuickMemoCard
              memos={snapshot?.recentMemos}
              totalCount={snapshot?.totalMemoCount}
            />
          </>
        }
        right={
          <>
            <ClockScheduleCard schedule={snapshot?.todaySchedule} />
            <NodeMatrixCard nodes={snapshot?.nodes} />
          </>
        }
      />

      <MemoComposerSheet />
      <MemoListSheet />
      <AICalibrateSheet providers={snapshot?.aiUsage} />
      <NodeDetailSheet nodes={snapshot?.nodes} />
      <ScheduleSheet />
    </>
  );
}
