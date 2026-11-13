import { ChildProcess, spawn } from 'child_process';
import http from 'http';
import os from 'os';
import path from 'path';
import fs from 'fs';

export interface RuntimeEndpoints {
  fastapi: string;
  gateway: string;
  auth: string;
  localService: string;
}

export class ElectronProcessOrchestrator {
  private repoRoot: string;
  private fastapiProcess: ChildProcess | null = null;
  private workerProcess: ChildProcess | null = null;
  private endpoints: RuntimeEndpoints;
  private isShuttingDown = false;

  constructor(repoRoot: string, endpoints?: Partial<RuntimeEndpoints>) {
    this.repoRoot = repoRoot;
    this.endpoints = {
      fastapi: endpoints?.fastapi || 'http://127.0.0.1:8000',
      gateway: endpoints?.gateway || 'http://127.0.0.1:51491',
      auth: endpoints?.auth || 'http://127.0.0.1:45899',
      localService: endpoints?.localService || 'http://127.0.0.1:8002',
    };
  }

  public getEndpoints(): RuntimeEndpoints {
    return { ...this.endpoints };
  }

  private resolvePythonBin(): string {
    const homeDir = os.homedir();
    const candidates = [
      path.join(homeDir, '.venvs', 'jeremie-ai-studio', 'bin', 'python'),
      path.join(homeDir, '.venvs', 'colab-ai-studio', 'bin', 'python'),
      path.join(this.repoRoot, '.venv', 'bin', 'python'),
      path.join(this.repoRoot, '.venv', 'Scripts', 'python.exe'),
    ];
    for (const candidate of candidates) {
      if (fs.existsSync(candidate)) {
        return candidate;
      }
    }
    return process.platform === 'win32' ? 'python' : 'python3';
  }

  private async terminateChildProcess(
    proc: ChildProcess | null,
    label: string,
    clearRef: () => void
  ): Promise<void> {
    if (!proc || !proc.pid) {
      return;
    }
    const pid = proc.pid;
    let exited = false;
    proc.once('exit', () => {
      exited = true;
    });
    try {
      proc.kill('SIGTERM');
    } catch {
      clearRef();
      return;
    }

    await new Promise<void>((resolve) => {
      const interval = setInterval(() => {
        if (exited || proc.exitCode !== null) {
          clearInterval(interval);
          clearTimeout(timeout);
          resolve();
        }
      }, 100);
      const timeout = setTimeout(() => {
        clearInterval(interval);
        resolve();
      }, 2500);
    });

    if (!exited && proc.exitCode === null) {
      console.warn(`[Orchestrator] Processus ${label} (${pid}) toujours actif, émission SIGKILL...`);
      try {
        proc.kill('SIGKILL');
      } catch {
        // Ignorer
      }
    }
    clearRef();
  }

  public async startLocalWorker(): Promise<void> {
    if (this.workerProcess) {
      return;
    }

    const workerUrl = 'http://127.0.0.1:8190';
    const alreadyUp = await this.probeHealth(`${workerUrl}/health`);
    if (alreadyUp) {
      console.log(`[Orchestrator] Worker Local GPU déjà actif sur ${workerUrl}`);
      return;
    }

    const workerScript = path.join(this.repoRoot, 'scripts', 'run_local_worker.py');
    if (!fs.existsSync(workerScript)) {
      return;
    }

    const pythonBin = this.resolvePythonBin();
    console.log(`[Orchestrator] Démarrage Worker Local GPU via ${pythonBin} sur ${workerUrl}...`);

    const wslLibDir = path.join(os.homedir(), '.local', 'lib', 'wsl');
    const existingLd = process.env.LD_LIBRARY_PATH;
    const ldLibraryPath = existingLd ? `${wslLibDir}:${existingLd}` : wslLibDir;

    this.workerProcess = spawn(pythonBin, [workerScript], {
      cwd: this.repoRoot,
      env: {
        ...process.env,
        PYTHONUNBUFFERED: '1',
        PYTHONPATH: this.repoRoot,
        LD_LIBRARY_PATH: ldLibraryPath,
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    this.workerProcess.stdout?.on('data', (chunk: Buffer) => {
      process.stdout.write(`[Worker] ${chunk}`);
    });

    this.workerProcess.stderr?.on('data', (chunk: Buffer) => {
      process.stderr.write(`[Worker] ${chunk}`);
    });

    this.workerProcess.on('exit', (code, signal) => {
      console.log(`[Orchestrator] Worker Local GPU terminé avec code ${code}, signal ${signal}`);
      this.workerProcess = null;
    });

    const workerReady = await this.waitForHealth(`${workerUrl}/health`, 15000);
    if (!workerReady) {
      await this.terminateChildProcess(this.workerProcess, 'Worker Local GPU', () => {
        this.workerProcess = null;
      });
      throw new Error(`[Orchestrator] Échec de la sonde de santé Worker Local GPU sur ${workerUrl}`);
    }
  }

  public async startFastAPI(): Promise<void> {
    try {
      await this.startLocalWorker();
    } catch (err) {
      console.warn('[Orchestrator] Avertissement au démarrage du Worker Local GPU:', err);
    }

    if (this.fastapiProcess) {
      return;
    }

    const url = new URL(this.endpoints.fastapi);
    const port = url.port || '8000';
    const host = url.hostname || '127.0.0.1';

    // Vérifie si l'API est déjà active (ex: dev server pré-existant)
    const alreadyUp = await this.probeHealth(this.endpoints.fastapi + '/api/health');
    if (alreadyUp) {
      console.log(`[Orchestrator] FastAPI déjà actif sur ${this.endpoints.fastapi}`);
      return;
    }

    const pythonBin = this.resolvePythonBin();
    console.log(`[Orchestrator] Démarrage FastAPI via ${pythonBin} sur ${host}:${port}...`);

    this.fastapiProcess = spawn(
      pythonBin,
      ['-m', 'uvicorn', 'app.main:app', '--host', host, '--port', port],
      {
        cwd: this.repoRoot,
        env: {
          ...process.env,
          PYTHONUNBUFFERED: '1',
        },
        stdio: ['ignore', 'pipe', 'pipe'],
      }
    );

    this.fastapiProcess.stdout?.on('data', (chunk: Buffer) => {
      process.stdout.write(`[FastAPI] ${chunk}`);
    });

    this.fastapiProcess.stderr?.on('data', (chunk: Buffer) => {
      process.stderr.write(`[FastAPI] ${chunk}`);
    });

    this.fastapiProcess.on('exit', (code, signal) => {
      console.log(`[Orchestrator] FastAPI terminé avec code ${code}, signal ${signal}`);
      this.fastapiProcess = null;
      if (!this.isShuttingDown) {
        console.warn('[Orchestrator] Arrêt inattendu de FastAPI !');
      }
    });

    // Attente active de la sonde de santé
    const ready = await this.waitForHealth(this.endpoints.fastapi + '/api/health', 15000);
    if (!ready) {
      await this.stopAll();
      throw new Error(`[Orchestrator] Échec de la sonde de santé FastAPI sur ${this.endpoints.fastapi}`);
    }
    console.log(`[Orchestrator] FastAPI est prêt et opérationnel sur ${this.endpoints.fastapi}`);
  }

  public async probeHealth(healthUrl: string): Promise<boolean> {
    return new Promise((resolve) => {
      try {
        const req = http.get(healthUrl, { timeout: 1500 }, (res) => {
          res.resume();
          resolve(res.statusCode === 200);
        });
        req.on('error', () => resolve(false));
        req.on('timeout', () => {
          req.destroy();
          resolve(false);
        });
      } catch {
        resolve(false);
      }
    });
  }

  public async waitForHealth(healthUrl: string, timeoutMs: number = 10000): Promise<boolean> {
    const startTime = Date.now();
    while (Date.now() - startTime < timeoutMs) {
      if (this.isShuttingDown) return false;
      const ok = await this.probeHealth(healthUrl);
      if (ok) return true;
      await new Promise((r) => setTimeout(r, 400));
    }
    return false;
  }

  public async stopAll(): Promise<void> {
    this.isShuttingDown = true;
    console.log('[Orchestrator] Arrêt des processus fils...');

    await this.terminateChildProcess(this.fastapiProcess, 'FastAPI', () => {
      this.fastapiProcess = null;
    });
    await this.terminateChildProcess(this.workerProcess, 'Worker Local GPU', () => {
      this.workerProcess = null;
    });

    console.log('[Orchestrator] Tous les sous-processus sont arrêtés.');
  }
}
