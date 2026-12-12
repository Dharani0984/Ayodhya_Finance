import {defineConfig,devices} from '@playwright/test';
import os from 'node:os';

const backendServerCommand=os.platform()==='win32'
  ? 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/e2e-backend.ps1'
  : 'bash ../scripts/e2e-backend.sh';

export default defineConfig({
  testDir:'./e2e',
  fullyParallel:false,
  reporter:'list',
  use:{baseURL:'http://127.0.0.1:5173',...devices['Desktop Chrome'],launchOptions:{...(process.env.PLAYWRIGHT_CHROMIUM_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_PATH}:{}),args:['--no-sandbox']}},
  webServer:[
    ...(process.env.PLAYWRIGHT_SKIP_BACKEND==='1'?[]:[
      {command:backendServerCommand,url:'http://127.0.0.1:8000/openapi.json',reuseExistingServer:!process.env.CI,timeout:180000},
    ]),
    {command:'npm run dev -- --host 127.0.0.1',url:'http://127.0.0.1:5173',reuseExistingServer:!process.env.CI,timeout:30000},
  ],
});
