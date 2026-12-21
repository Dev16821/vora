import { useCallback, useEffect, useState } from 'react'

export function parseRoute(): string {
  const raw = window.location.hash.replace(/^#\/?/, '').trim()
  return raw || 'chat'
}

export function useRoute(): [string, (route: string) => void] {
  const [route, setRoute] = useState(parseRoute)
  useEffect(() => {
    const onHash = () => setRoute(parseRoute())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  const navigate = useCallback((next: string) => {
    window.location.hash = `#/${next}`
  }, [])
  return [route, navigate]
}
