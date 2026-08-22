// src/api/config.ts

const desktopApiBase = import.meta.env.VITE_DESKTOP_API_BASE_URL;
const desktopStaticBase = import.meta.env.VITE_DESKTOP_STATIC_BASE_URL;

export const API_BASE_URL = desktopApiBase
  || (import.meta.env.DEV ? '/api' : 'https://ragqa.asmi1e.us.ci/api');

export const STATIC_BASE_URL = desktopStaticBase
  || (import.meta.env.DEV ? window.location.origin : 'https://ragqa.asmi1e.us.ci');
