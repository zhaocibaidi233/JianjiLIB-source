import { createRouter, createWebHistory } from 'vue-router'
import { auth, can, ensureAuthReady } from './lib/auth'
import { readerAuth, ensureReaderReady } from './lib/readerAuth'
import { collectRoutePrefetchLoaders, scheduleIdlePrefetch } from './lib/routePrefetch'
import { abortCancelableRequests } from './lib/api'
import { ensureLayoutStyles, layoutForRoute } from './lib/layoutStyles'

const AdminShell = () => import('./admin/AdminShell.vue')
const Dashboard = () => import('./admin/views/Dashboard.vue')
const Circulation = () => import('./admin/views/Circulation.vue')
const ClassLoans = () => import('./admin/views/ClassLoans.vue')
const Readers = () => import('./admin/views/Readers.vue')
const ReaderDetail = () => import('./admin/views/ReaderDetail.vue')
const RecordDetail = () => import('./admin/views/RecordDetail.vue')
const LegacyRecordList = () => import('./legacy/views/RecordList.vue')
const LegacyRecordEdit = () => import('./legacy/views/RecordEdit.vue')
const LegacyBarcodes = () => import('./legacy/views/Barcodes.vue')
const Labels = () => import('./admin/views/Labels.vue')
const Inventory = () => import('./admin/views/Inventory.vue')
const InventorySession = () => import('./admin/views/InventorySession.vue')
const Inspect = () => import('./admin/views/Inspect.vue')
const Dictionaries = () => import('./admin/views/Dictionaries.vue')
const Property = () => import('./admin/views/Property.vue')
const Accession = () => import('./admin/views/Accession.vue')
const Resources = () => import('./admin/views/Resources.vue')
const ImportExport = () => import('./admin/views/ImportExport.vue')
const Logs = () => import('./admin/views/Logs.vue')
const Reservations = () => import('./admin/views/Reservations.vue')
const Recommendations = () => import('./admin/views/Recommendations.vue')
const Acquisition = () => import('./admin/views/Acquisition.vue')
const Stats = () => import('./admin/views/Stats.vue')
const Assessment = () => import('./admin/views/Assessment.vue')
const Settings = () => import('./admin/views/Settings.vue')
const Users = () => import('./admin/views/Users.vue')
const Account = () => import('./admin/views/Account.vue')
const NoAccess = () => import('./admin/views/NoAccess.vue')
const ReaderShell = () => import('./reader/ReaderShell.vue')
const ReaderDiscovery = () => import('./reader/Discovery.vue')
const ReaderCatalog = () => import('./reader/Catalog.vue')
const ReaderLoans = () => import('./reader/MyLoans.vue')
const ReaderSeats = () => import('./reader/Seats.vue')
const ReaderAccount = () => import('./reader/Account.vue')
const ReaderSelfService = () => import('./reader/SelfService.vue')

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/admin' },
    {
      path: '/login',
      component: () => import('./views/Login.vue'),
      meta: { title: '登录' },
    },
    {
      path: '/admin',
      component: AdminShell,
      children: [
        {
          path: '',
          component: Dashboard,
          meta: { title: '工作台', subtitle: '今天的流通、待办与馆藏概况' },
        },
        {
          path: 'circulation',
          component: Circulation,
          meta: {
            title: '借还台',
            subtitle: '外借、归还、续借与逾期处理',
            module: 'circulation',
          },
        },
        {
          path: 'class-loans',
          component: ClassLoans,
          meta: {
            title: '整班借阅',
            subtitle: '班级图书角批量借出、逐册/整班归还与清单导出',
            module: 'circulation',
          },
        },
        {
          path: 'inventory',
          component: Inventory,
          meta: {
            title: '盘点',
            subtitle: '扫码对账，只出清单不改馆藏',
            module: 'circulation',
          },
        },
        {
          path: 'inventory/:id',
          component: InventorySession,
          meta: {
            title: '盘点明细',
            subtitle: '扫描进度、漏盘与外借未归清单',
            module: 'circulation',
          },
        },
        {
          path: 'readers',
          component: Readers,
          meta: {
            title: '读者',
            subtitle: '读者档案、状态与借阅历史',
            module: 'readers',
          },
        },
        {
          path: 'readers/:id',
          component: ReaderDetail,
          meta: {
            title: '读者档案',
            subtitle: '外借、历史与费用记录',
            module: 'readers',
          },
        },
        {
          path: 'reservations',
          component: Reservations,
          meta: {
            title: '预约到书',
            subtitle: '预约队列、到书通知与保留期',
            module: 'circulation',
          },
        },
        {
          path: 'recommendations',
          component: Recommendations,
          meta: {
            title: '图书推荐',
            subtitle: '馆员精选、热门借阅与新到图书',
            module: 'circulation',
            wide: true,
          },
        },
        {
          path: 'acquisitions',
          component: Acquisition,
          meta: {
            title: '荐购与受赠',
            subtitle: '来源登记、审议确认与备案',
            module: 'circulation',
          },
        },
        {
          path: 'records',
          component: LegacyRecordList,
          meta: {
            title: '图书库',
            subtitle: '编目成品库与馆藏记录',
            module: 'records',
            legacy: true,
          },
        },
        {
          path: 'records/new',
          component: LegacyRecordEdit,
          meta: {
            title: '新增图书',
            subtitle: '套录、著录、质检与馆藏条码',
            module: 'records',
            legacy: true,
            write: true,
          },
        },
        {
          path: 'records/temp',
          component: LegacyRecordEdit,
          meta: {
            title: '套录底稿',
            subtitle: '校对套录字段后入库',
            module: 'records',
            legacy: true,
            write: true,
          },
        },
        {
          path: 'records/:id/edit',
          component: LegacyRecordEdit,
          meta: {
            title: '编辑书目',
            subtitle: '修改著录字段、分类与馆藏',
            module: 'records',
            legacy: true,
            write: true,
          },
        },
        {
          path: 'records/:id',
          component: RecordDetail,
          meta: {
            title: '书目详情',
            subtitle: '馆藏、MARC 字段与质检结果',
            module: 'records',
          },
        },
        {
          path: 'resources',
          component: Resources,
          meta: {
            title: '资源库',
            subtitle: '套录原料库与书商数据',
            module: 'resources',
          },
        },
        {
          path: 'io',
          component: ImportExport,
          meta: {
            title: '导入导出',
            subtitle: '书目文件、Excel 与后台任务',
            module: 'io',
          },
        },
        {
          path: 'barcodes',
          component: LegacyBarcodes,
          meta: {
            title: '条码管理',
            subtitle: '全馆条码、注销与恢复',
            module: 'barcodes',
            legacy: true,
          },
        },
        {
          path: 'labels',
          component: Labels,
          meta: {
            title: '书标打印',
            subtitle: '书标预览、版式设置与批量打印',
            module: 'labels',
            legacy: true,
          },
        },
        {
          path: 'inspect',
          component: Inspect,
          meta: {
            title: '数据体检',
            subtitle: '全库质量问题扫描与定位',
            module: 'inspect',
          },
        },
        {
          path: 'dictionaries',
          component: Dictionaries,
          meta: {
            title: '字典中心',
            subtitle: '馆藏地点、语种与著录候选',
            module: 'dictionaries',
          },
        },
        {
          path: 'logs',
          component: Logs,
          meta: {
            title: '操作日志',
            subtitle: '书目变更记录与责任人',
            module: 'records',
          },
        },
        {
          path: 'stats',
          component: Stats,
          meta: {
            title: '统计分析',
            subtitle: '在架口径总览、五个维度与编目工作量',
            module: 'stats',
          },
        },
        {
          path: 'assessment',
          component: Assessment,
          meta: {
            title: '达标评估报表',
            subtitle: '生均藏书、流通率、借阅率、剔旧率与分类占比',
            module: 'stats',
          },
        },
        {
          path: 'property',
          component: Property,
          meta: {
            title: '财产登记',
            subtitle: '按册出账的进书清册',
            module: 'stats',
          },
        },
        {
          path: 'accession',
          component: Accession,
          meta: {
            title: '登录账',
            subtitle: '总括登录与个别登录，资产台账口径',
            module: 'stats',
          },
        },
        {
          path: 'settings',
          component: Settings,
          meta: {
            title: '全局设置',
            subtitle: '图书库、资源库、编目规则与数据工具',
            module: 'settings',
            // 只要求 settings read：出厂「编目员」角色是 settings 只读、dictionaries/records 可写，
            // 字典中心与操作日志的分区挂在本页（Settings.vue 的 visibleSections）。
            // 若这里要求 write，编目员点侧栏「全局设置」会被挡到 no-access，两个分区也就没了入口。
            // 写操作一律由页内 canWrite（settings write）与各分区自身权限控制。
          },
        },
        {
          path: 'users',
          component: Users,
          meta: {
            title: '用户与权限',
            subtitle: '账号、角色权限、注册申请与接口凭据',
            module: 'users',
            write: true,
          },
        },
        {
          path: 'account',
          component: Account,
          meta: {
            title: '我的账号',
            subtitle: '个人信息、密码与登录状态',
          },
        },
        {
          path: 'no-access',
          component: NoAccess,
          meta: { title: '暂无访问权限' },
        },
      ],
    },
    {
      path: '/reader',
      component: ReaderShell,
      children: [
        { path: '', component: ReaderDiscovery, meta: { title: '发现' } },
        { path: 'catalog', component: ReaderCatalog, meta: { title: '馆藏检索' } },
        { path: 'loans', component: ReaderLoans, meta: { title: '我的借阅' } },
        { path: 'self-service', component: ReaderSelfService, meta: { title: '自助借还' } },
        { path: 'seats', component: ReaderSeats, meta: { title: '座位预约' } },
        { path: 'account', component: ReaderAccount, meta: { title: '我的账号' } },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/admin' },
  ],
})

router.beforeEach(async (to) => {
  // FE-04：按布局按需加载样式，先等样式就位再渲染页面，避免样式缺失闪烁。
  await ensureLayoutStyles(layoutForRoute(to))

  if (to.path === '/reader' || to.path.startsWith('/reader/')) {
    await ensureReaderReady()
    if (!readerAuth.authenticated) {
      return {
        path: '/login',
        query: { portal: 'reader', redirect: to.fullPath === '/reader' ? undefined : to.fullPath },
      }
    }
    return true
  }

  await ensureAuthReady()

  // 后端状态不可达（4.2 Fail-Open 修复）：安全默认不放行后台，避免在没有鉴权
  // 依据的情况下露出路由与写按钮；回登录页由其展示重试（unavailable 查询标记）。
  if (auth.unavailable) {
    if (to.path !== '/login') {
      const query: Record<string, string> = { unavailable: '1' }
      if (to.fullPath !== '/') query.redirect = to.fullPath
      return { path: '/login', query }
    }
    return true
  }

  if (!auth.enabled) return true

  if (!auth.authenticated) {
    if (to.path === '/login') return true
    return { path: '/login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  }

  if (to.path === '/login') {
    // 馆员已登录时仍允许打开读者登录页，两套会话互不影响
    if (to.query.portal === 'reader') return true
    return '/admin'
  }
  if (to.path === '/admin/no-access') return true
  // read 页对「可读」放行；声明了 `write: true` 的页面（编目写入、全局设置、
  // 用户管理）要求 write 级——只读角色进这些页本来就什么都保存不了，早一步
  // 拦在门外比进页面后处处按钮置灰清楚（2026-10-25 审查 P2-1）。
  // 混合页（借还台、读者档案等）保持 read 级放行，写操作由各视图的按钮级
  // `can(module, 'write')` 控制。
  if (!can(to.meta.module, to.meta.write ? 'write' : 'read')) return '/admin/no-access'
  return true
})

let routePrefetchStarted = false

router.afterEach((to) => {
  // FE-06：离开页面时取消在途的可安全取消请求（GET 列表/详情），提交类请求保留。
  abortCancelableRequests()

  const title = to.meta.title || '简籍'
  document.title = `${title} · 简籍 JIANJI`

  // P1-14：进入后台并且首屏渲染完成后，空闲时预取有权限的页面 chunk，
  // 首次点进「图书库 / 借还台」等重页面不再现下载。仅触发一次，失败静默。
  if (!routePrefetchStarted && (to.path === '/admin' || to.path.startsWith('/admin/'))) {
    routePrefetchStarted = true
    scheduleIdlePrefetch(collectRoutePrefetchLoaders(router.getRoutes(), can))
  }
})

// —— 被动 401 处理 ——
// 馆员会话失效（`jianji:session-expired`）不再直接跳登录页：由会话模块就地
// 弹重登录框，保留表单与滚动位置（FE-02）。读者门户会话失效仍按原路跳登录。
window.addEventListener('jianji:reader-unauthorized', () => {
  const current = router.currentRoute.value
  if (current.path.startsWith('/reader')) {
    void router.push({
      path: '/login',
      query: { portal: 'reader', redirect: current.fullPath },
    })
  }
})
