import { renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Api, Point } from './api'
import { useRoadLines } from './Operations'
import type { MapLine } from './RouteMap'

const straight: MapLine[] = [{
  key: 'van-1:1', color: '#117a6e', vehicle: 'van-1',
  points: [{ latitude: -33.43, longitude: -70.65 }, { latitude: -33.42, longitude: -70.61 }],
}]
const road: Point[] = [
  { latitude: -33.43, longitude: -70.65 }, { latitude: -33.425, longitude: -70.63 }, { latitude: -33.42, longitude: -70.61 },
]

function fakeApi(json: (...args: unknown[]) => Promise<unknown>) {
  return { json } as unknown as Api
}

describe('useRoadLines', () => {
  it('replaces straight connections with street geometry', async () => {
    const json = vi.fn().mockResolvedValue({ points: road })
    const api = fakeApi(json)
    const { result, unmount } = renderHook(() => useRoadLines(api, straight, true))
    await waitFor(() => expect(result.current[0].road).toBe(true))
    expect(result.current[0].points).toHaveLength(3)
    expect(json).toHaveBeenCalledWith('/v4/geo/routes/geometry', 'POST', { points: straight[0].points })
    unmount()
  })

  it('keeps the straight line when the provider fails', async () => {
    const json = vi.fn().mockRejectedValue(new Error('502'))
    const api = fakeApi(json)
    const { result, unmount } = renderHook(() => useRoadLines(api, straight, true))
    await waitFor(() => expect(json).toHaveBeenCalled())
    expect(result.current[0].road).toBeUndefined()
    expect(result.current[0].points).toHaveLength(2)
    unmount()
  })

  it('does not call the API when geometry is disabled', () => {
    const json = vi.fn()
    const api = fakeApi(json)
    const { result, unmount } = renderHook(() => useRoadLines(api, straight, false))
    expect(json).not.toHaveBeenCalled()
    expect(result.current).toBe(straight)
    unmount()
  })
})
