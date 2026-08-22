import { createRouter, createWebHistory } from 'vue-router';
import Login from '../views/Login.vue';
import Chat from '../views/Chat.vue';
import Profile from '../views/Profile.vue';
import Admin from '../views/Admin.vue';
import GraphView from '../views/GraphView.vue';
import Landing from '../views/Landing.vue';
import Quiz from '../views/Quiz.vue'; 
import AiSettings from '../views/AiSettings.vue';
import EmbedReport from '../views/EmbedReport.vue';
import SouthStation from '../views/SouthStation.vue';
const routes = [
  { 
    path: '/', 
    name: 'Landing', 
    component: Landing,
    meta: { requiresAuth: true } // 必须登录后才能选择功能
  },
  { path: '/login', name: 'Login', component: Login },
  {
    path: '/embed/report',
    name: 'EmbedReport',
    component: EmbedReport
  },
  { 
    path: '/chat', 
    name: 'Chat', 
    component: Chat,
    meta: { requiresAuth: true }
  },
  { 
    path: '/profile', 
    name: 'Profile', 
    component: Profile,
    meta: { requiresAuth: true }
  },
  {
    path: '/south-station',
    name: 'SouthStation',
    component: SouthStation,
    meta: { requiresAuth: true }
  },
   { 
    path: '/admin', 
    name: 'Admin', 
    component: Admin,
    meta: { requiresAuth: true }
  },
  { 
    path: '/graph', 
    name: 'Graph', 
    component: GraphView,
    meta: { requiresAuth: true }
  },
  { 
    path: '/quiz', 
    name: 'Quiz', 
    component: Quiz, 
    meta: { requiresAuth: true } 
  },
  { 
  path: '/ai-settings', 
  name: 'AiSettings', 
  component: AiSettings,
  meta: { requiresAuth: true } 
},
];

const router = createRouter({
  history: createWebHistory(),
  routes,
});

router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('access_token');
  
  if (to.meta.requiresAuth && !token) {
    // 没登录且访问受限页面 -> 去登录
    next('/login');
  } else if (to.path === '/login' && token) {
    // 已登录且访问登录页 -> 去聊天
    next('/chat');
  } else {
    next();
  }
});

export default router;
