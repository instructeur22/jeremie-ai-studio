import React, { useCallback, useEffect, useRef, useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Cpu, HardDrive, RefreshCw, Server } from 'lucide-react';
import { apiClient } from '../../services/apiClient';
import type { HealthResponse } from '../../types/studio';

export const WorkerStatusAvatar: React.FC = () => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isMountedRef = useRef(true);
  const requestSeqRef = useRef(0);

  const fetchStatus = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    try {
      setLoading(true);
      setError(null);
      const h = await apiClient.getHealth();
      if (!isMountedRef.current || seq !== requestSeqRef.current) return;
      setHealth(h);
    } catch (err) {
      if (!isMountedRef.current || seq !== requestSeqRef.current) return;
      setHealth(null);
      setError(err instanceof Error ? err.message : 'Erreur télémétrie');
    } finally {
      if (isMountedRef.current && seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    void fetchStatus();
    const interval = setInterval(() => {
      void fetchStatus();
    }, 15000);
    return () => {
      isMountedRef.current = false;
      clearInterval(interval);
    };
  }, [fetchStatus]);

  const reachable = !error && (health?.worker?.reachable ?? false);
  const gpuName = health?.host?.gpu?.name || health?.worker?.gpu || null;
  const vramFreeMb = health?.host?.gpu?.vramFreeMb ?? health?.worker?.vramFreeMb;
  const vramTotalGb = health?.host?.gpu?.vramTotalGb;

  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label="Statut worker local GPU"
          className="relative p-1.5 rounded-full border border-border-strong bg-surface-raised hover:bg-surface-hover transition-colors shadow-sm flex items-center justify-center"
        >
          <div
            className="w-6 h-6 rounded-full flex items-center justify-center bg-engine-local text-white"
          >
            <Cpu className="w-3.5 h-3.5 text-white" />
          </div>
          <span
            className={`absolute bottom-0 right-0 w-2.5 h-2.5 rounded-full border-2 border-surface-base ${
              reachable ? 'bg-status-ok' : 'bg-status-error'
            }`}
          />
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={8}
          className="w-80 bg-surface-raised text-content-primary rounded-2xl shadow-raised border border-border-strong p-4 z-50 animate-in fade-in zoom-in-95 space-y-3"
        >
          <div className="flex items-center justify-between border-b border-border-subtle pb-2.5">
            <div className="flex items-center gap-2">
              <Server className="w-4 h-4 text-status-ok" />
              <h3 className="text-xs font-semibold text-content-primary">
                Mode Local · RTX GPU
              </h3>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-label="Rafraîchir le statut du worker"
                onClick={fetchStatus}
                disabled={loading}
                className="p-1 text-content-secondary hover:text-content-primary rounded-lg hover:bg-surface-hover transition-colors"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>
          {error && (
            <div className="p-2.5 bg-status-error/10 border border-status-error/30 text-status-error text-xs rounded-lg">
              {error}
            </div>
          )}
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between py-1 border-b border-border-subtle">
              <span className="text-content-secondary">Statut du worker :</span>
              <span className={`font-medium ${reachable ? 'text-status-ok' : 'text-status-error'}`}>
                {reachable ? 'En ligne (100 % Local)' : 'Inaccessible'}
              </span>
            </div>
            {gpuName && (
              <div className="flex items-center justify-between py-1 border-b border-border-subtle gap-2">
                <span className="text-content-secondary flex items-center gap-1 shrink-0"><Cpu className="w-3.5 h-3.5 text-content-muted" /> GPU :</span>
                <span className="font-mono text-content-primary truncate">{gpuName}</span>
              </div>
            )}
            {vramFreeMb != null && (
              <div className="flex items-center justify-between py-1 border-b border-border-subtle">
                <span className="text-content-secondary flex items-center gap-1"><HardDrive className="w-3.5 h-3.5 text-content-muted" /> VRAM :</span>
                <span className="font-mono text-content-primary">
                  {vramFreeMb} Mo libre{vramTotalGb != null ? ` / ${vramTotalGb} Go` : ''}
                </span>
              </div>
            )}
            {health?.worker?.latencyMs != null && (
              <div className="flex items-center justify-between py-1">
                <span className="text-content-secondary">Latence locale :</span>
                <span className="font-mono text-content-primary">{health.worker.latencyMs} ms</span>
              </div>
            )}
          </div>
          <Popover.Arrow className="fill-surface-raised" />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
