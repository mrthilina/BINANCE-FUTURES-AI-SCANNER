import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.thilina.okxsignaldsk',
  appName: 'OKX Signal Desk',
  webDir: 'www',
  server: {
    url: 'https://binance-futures-ai-scanner-mrthilina.vercel.app',
    cleartext: false,
    allowNavigation: [
      'binance-futures-ai-scanner-mrthilina.vercel.app',
      '*.vercel.app'
    ]
  },
  android: {
    allowMixedContent: false
  }
};

export default config;
