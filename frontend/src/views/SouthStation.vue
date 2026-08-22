<template>
  <div class="station-page">
    <div class="bg-blob blob-1"></div>
    <div class="bg-blob blob-2"></div>

    <main class="station-shell">
      <header class="station-header">
        <div>
          <span class="eyebrow">枢纽片区体检</span>
          <h1>南京南站片区交通体检与仿真推演</h1>
        </div>
        <el-button type="primary" round @click="playSimulation">
          播放推演
        </el-button>
      </header>

      <section class="dashboard">
        <div class="map-panel">
          <div class="map-title">
            <strong>片区示意图</strong>
            <span>{{ currentStage.time }} 运行态势</span>
          </div>
          <div class="map-canvas">
            <div ref="mapRef" class="amap-canvas"></div>
            <div v-if="mapHint" class="map-hint">{{ mapHint }}</div>
          </div>
        </div>

        <aside class="metric-panel">
          <div v-for="item in metrics" :key="item.label" class="metric-card">
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
            <small>{{ item.desc }}</small>
          </div>
        </aside>
      </section>

      <footer class="timeline-panel">
        <div
          v-for="(stage, index) in stages"
          :key="stage.time"
          class="stage-item"
          :class="{ active: index === activeIndex, done: index < activeIndex }"
        >
          <span>{{ stage.time }}</span>
          <strong>{{ stage.name }}</strong>
        </div>
      </footer>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';

const firstStage = { time: '07:30', name: '早高峰启动', speed: 36, queue: 180, delay: 1.28, risk: '中', level: 1 };

const stages = [
  firstStage,
  { time: '07:50', name: '进站流增强', speed: 29, queue: 360, delay: 1.64, risk: '中高', level: 2 },
  { time: '08:10', name: '拥堵峰值', speed: 22, queue: 620, delay: 2.08, risk: '高', level: 3 },
  { time: '08:30', name: '逐步消散', speed: 31, queue: 290, delay: 1.52, risk: '中', level: 2 }
];

const activeIndex = ref(0);
const mapRef = ref<HTMLElement | null>(null);
const mapHint = ref('');
let timer: number | null = null;
let mapInstance: any = null;
let riskCircle: any = null;
let stationMarker: any = null;

const stationCenter = [118.79825, 31.97068];

const currentStage = computed(() => stages[activeIndex.value] || firstStage);

const metrics = computed(() => [
  { label: '平均速度', value: `${currentStage.value.speed} km/h`, desc: '枢纽周边主通道' },
  { label: '排队长度', value: `${currentStage.value.queue} m`, desc: '落客区与匝道合计' },
  { label: '延误指数', value: currentStage.value.delay.toFixed(2), desc: '相对自由流状态' },
  { label: '拥堵风险', value: currentStage.value.risk, desc: '片区综合风险等级' }
]);

const stageColor = computed(() => {
  if (currentStage.value.level >= 3) return '#ef4444';
  if (currentStage.value.level >= 2) return '#f59e0b';
  return '#16a34a';
});

const loadAmap = async (key: string) => {
  if ((window as any).AMap) return;
  const securityCode = String(import.meta.env.VITE_AMAP_SECURITY_JS_CODE || '').trim();
  if (securityCode) {
    (window as any)._AMapSecurityConfig = { securityJsCode: securityCode };
  }
  await new Promise<void>((resolve, reject) => {
    const oldScript = document.getElementById('amap-sdk-loader');
    if (oldScript) {
      oldScript.addEventListener('load', () => resolve(), { once: true });
      oldScript.addEventListener('error', () => reject(new Error('load fail')), { once: true });
      return;
    }
    const script = document.createElement('script');
    script.id = 'amap-sdk-loader';
    script.src = `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(key)}`;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error('load fail'));
    document.body.appendChild(script);
  });
};

const updateMapStage = () => {
  const AMap = (window as any).AMap;
  if (!AMap || !mapInstance) return;
  const color = stageColor.value;
  if (riskCircle) {
    riskCircle.setOptions({
      radius: 420 + currentStage.value.level * 210,
      strokeColor: color,
      fillColor: color,
      strokeOpacity: 0.72,
      fillOpacity: currentStage.value.level >= 3 ? 0.18 : 0.1
    });
  }
};

const initMap = async () => {
  if (!mapRef.value) return;
  const key = String(import.meta.env.VITE_AMAP_WEB_KEY || '').trim();
  if (!key) {
    mapHint.value = '未配置 VITE_AMAP_WEB_KEY，当前无法加载高德底图。';
    return;
  }

  try {
    await loadAmap(key);
    const AMap = (window as any).AMap;
    mapInstance = new AMap.Map(mapRef.value, {
      zoom: 15,
      center: stationCenter,
      viewMode: '2D',
      mapStyle: 'amap://styles/normal'
    });

    stationMarker = new AMap.Marker({
      position: stationCenter,
      title: '南京南站',
      label: {
        content: '南京南站',
        direction: 'top'
      }
    });
    mapInstance.add(stationMarker);

    riskCircle = new AMap.Circle({
      center: stationCenter,
      radius: 520,
      strokeWeight: 2,
      strokeColor: stageColor.value,
      fillColor: stageColor.value,
      fillOpacity: 0.1
    });
    mapInstance.add(riskCircle);
    updateMapStage();
    mapHint.value = '';
  } catch (e) {
    mapHint.value = '高德底图加载失败，请检查前端地图 Key 配置。';
  }
};

const stopTimer = () => {
  if (timer !== null) {
    window.clearInterval(timer);
    timer = null;
  }
};

const playSimulation = () => {
  stopTimer();
  activeIndex.value = 0;
  timer = window.setInterval(() => {
    if (activeIndex.value >= stages.length - 1) {
      stopTimer();
      return;
    }
    activeIndex.value += 1;
  }, 900);
};

onUnmounted(() => {
  stopTimer();
  if (mapInstance && typeof mapInstance.destroy === 'function') {
    mapInstance.destroy();
    mapInstance = null;
  }
});

onMounted(async () => {
  await nextTick();
  await initMap();
});

watch(activeIndex, () => {
  updateMapStage();
});
</script>

<style scoped lang="scss">
.station-page {
  min-height: 100vh;
  width: 100vw;
  background: var(--ai-gradient-soft);
  position: relative;
  overflow: hidden;
  padding: 28px;
}

.bg-blob {
  position: absolute;
  border-radius: 50%;
  filter: blur(80px);
  opacity: 0.5;
}

.blob-1 {
  width: 460px;
  height: 460px;
  background: rgba(37, 99, 235, 0.22);
  top: -150px;
  left: -120px;
}

.blob-2 {
  width: 380px;
  height: 380px;
  background: rgba(124, 58, 237, 0.18);
  right: -100px;
  bottom: -90px;
}

.station-shell {
  position: relative;
  z-index: 1;
  max-width: 1180px;
  margin: 0 auto;
  min-height: calc(100vh - 56px);
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.station-header,
.dashboard,
.timeline-panel {
  background: rgba(255, 255, 255, 0.84);
  border: 1px solid var(--ai-border);
  border-radius: 24px;
  box-shadow: var(--ai-shadow-sm);
  backdrop-filter: blur(22px);
}

.station-header {
  padding: 24px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 18px;

  .eyebrow {
    color: var(--ai-primary);
    font-size: 13px;
    font-weight: 800;
  }

  h1 {
    margin: 8px 0 0;
    font-size: 30px;
    color: var(--ai-text);
    letter-spacing: 0;
  }
}

.dashboard {
  flex: 1;
  padding: 18px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: 18px;
}

.map-panel {
  min-height: 480px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.map-title {
  display: flex;
  justify-content: space-between;
  color: var(--ai-text-muted);

  strong {
    color: var(--ai-text);
  }
}

.map-canvas {
  flex: 1;
  position: relative;
  overflow: hidden;
  border-radius: 20px;
  background: rgba(248, 250, 252, 0.92);
}

.amap-canvas {
  width: 100%;
  height: 100%;
}

.map-hint {
  position: absolute;
  left: 18px;
  bottom: 18px;
  padding: 10px 12px;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid var(--ai-border);
  color: var(--ai-text-muted);
  font-size: 13px;
  box-shadow: var(--ai-shadow-sm);
}

.metric-panel {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

.metric-card {
  padding: 18px;
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.78);
  border: 1px solid var(--ai-border);

  span {
    display: block;
    color: var(--ai-text-muted);
    font-size: 13px;
    font-weight: 700;
  }

  strong {
    display: block;
    margin-top: 8px;
    font-size: 26px;
    color: var(--ai-text);
  }

  small {
    display: block;
    margin-top: 6px;
    color: var(--ai-text-soft);
  }
}

.timeline-panel {
  padding: 16px;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.stage-item {
  padding: 14px;
  border-radius: 16px;
  background: rgba(248, 250, 252, 0.76);
  border: 1px solid transparent;
  transition: all 0.25s ease;

  span,
  strong {
    display: block;
  }

  span {
    color: var(--ai-text-muted);
    font-size: 13px;
    font-weight: 800;
  }

  strong {
    margin-top: 6px;
    color: var(--ai-text);
  }
}

.stage-item.done {
  border-color: rgba(37, 99, 235, 0.18);
}

.stage-item.active {
  background: var(--ai-gradient);
  box-shadow: var(--ai-shadow-glow);

  span,
  strong {
    color: #fff;
  }
}

@media (max-width: 860px) {
  .station-page {
    padding: 16px;
  }

  .station-header,
  .dashboard {
    grid-template-columns: 1fr;
  }

  .station-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .dashboard {
    display: flex;
    flex-direction: column;
  }

  .map-panel {
    min-height: 380px;
  }

  .timeline-panel {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
