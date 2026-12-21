import { Suspense, lazy, useState } from 'react'
import { HaltedBanner, Sidebar, ToastHost, TopBar } from './components/layout'
import { useRoute } from './lib/router'
import { AppProvider } from './state/AppContext'

const Chat = lazy(() => import('./screens/Chat'))
const Overview = lazy(() => import('./screens/Overview'))
const Apps = lazy(() => import('./screens/Apps'))
const System = lazy(() => import('./screens/System'))
const Files = lazy(() => import('./screens/Files'))
const Activity = lazy(() => import('./screens/Activity'))
const Documents = lazy(() => import('./screens/Documents'))
const Web = lazy(() => import('./screens/Web'))
const Voice = lazy(() => import('./screens/Voice'))
const Security = lazy(() => import('./screens/Security'))
const Settings = lazy(() => import('./screens/Settings'))

/* eslint-disable @typescript-eslint/no-explicit-any */
const SCREENS: Record<string, React.ComponentType<any>> = {
  chat: Chat,
  overview: Overview,
  apps: Apps,
  system: System,
  files: Files,
  activity: Activity,
  documents: Documents,
  web: Web,
  voice: Voice,
  security: Security,
  settings: Settings,
}

function ScreenLoader() {
  return (
    <div className="flex h-full w-full flex-col gap-3 p-6" aria-busy="true">
      <div className="skeleton h-4 w-1/3" />
      <div className="skeleton h-3 w-2/3" />
      <div className="skeleton h-3 w-1/2" />
      <div className="skeleton mt-4 h-40 w-full" />
    </div>
  )
}

function Shell() {
  const [route, navigate] = useRoute()
  const [collapsed, setCollapsed] = useState(false)
  const Screen = SCREENS[route] ?? SCREENS.chat
  return (
    <div className="flex h-full min-h-0">
      <Sidebar route={route} navigate={navigate} collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar route={route} navigate={navigate} />
        <HaltedBanner />
        <main className="min-h-0 flex-1 overflow-hidden">
          <Suspense fallback={<ScreenLoader />}>
            <Screen navigate={navigate} />
          </Suspense>
        </main>
      </div>
      <ToastHost />
    </div>
  )
}

export default function App() {
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  )
}
