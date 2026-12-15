import { useCallback, useEffect, useState } from 'react'
import { api, fmtDate } from './api.js'
import { ErrorNote } from './ui.jsx'

const PRIORITY = { high: 'Must fix', medium: 'Should fix', low: 'Nice to have' }

// What the review asked the team to change. Points the tools can see tick themselves after the fix is saved and
// checked again; the rest the team ticks by hand. Refreshes every 15 seconds, so the list keeps up with the work.
export default function ReviewPoints({ url, canMark = false, onOpen }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => api(url).then((d) => { setData(d); setError('') }).catch((e) => setError(e.message)), [url])
  useEffect(() => {
    load()
    const timer = setInterval(load, 15000)
    return () => clearInterval(timer)
  }, [load])
  if (!data) return error ? <ErrorNote error={error} /> : <p className="hint">Loading the review points…</p>
  if (!data.total) return <p className="hint">The review found nothing to fix.</p>
  const mark = async (point) => {
    try {
      setData(await api(`${url}/${point.key}`, { method: 'POST', body: { done: point.status !== 'done' } }))
    } catch (e) {
      setError(e.message)
    }
  }
  return (
    <div className="rp">
      <div className="rp-head">
        <b>{data.closed} of {data.total} done</b>
        <div className="guide-bar" aria-hidden="true"><span style={{ width: `${Math.round((data.closed / data.total) * 100)}%` }} /></div>
        <span className="hint">
          {data.checking ? 'Checking the latest save…'
            : data.checked_at ? `The workspace was last checked ${fmtDate(data.checked_at)}. Each save is checked again.`
              : 'Save your fixes in the workspace and they are checked.'}
        </span>
      </div>
      <ErrorNote error={error} />
      <ol className="rp-list">
        {data.points.map((p) => (
          <li key={p.key} className={`rp-item ${p.status}`}>
            <span className="rp-mark" aria-label={p.status === 'open' ? 'To do' : 'Done'}>{p.status === 'open' ? '' : '✓'}</span>
            <div>
              <div className="rp-title"><span className={`rp-pri ${p.priority}`}>{PRIORITY[p.priority]}</span>{p.title}</div>
              {p.status === 'open' && <p className="rp-how"><b>How to fix:</b> {p.how}</p>}
              {p.status === 'open' && p.where.length > 0 && (
                <div className="rp-where">
                  {[...new Set(p.where)].slice(0, 4).map((w) => (onOpen
                    ? <button key={w} className="small" onClick={() => onOpen(w.replace(/:\d+$/, ''))}>{w}</button>
                    : <code key={w}>{w}</code>))}
                </div>
              )}
              <div className="rp-state">
                <span>
                  {p.check === 'auto'
                    ? (p.status === 'fixed' ? 'Fixed: the latest check no longer finds it.'
                      : `Still found${p.left > 1 ? ` (${p.left})` : ''}. Fix it and save: this ticks itself.`)
                    : p.status === 'done' ? `Marked done${p.marked_by ? ` by ${p.marked_by}` : ''}.` : 'Tick this when it is done.'}
                </span>
                {canMark && p.check === 'manual' && (
                  <button className="small" onClick={() => mark(p)}>{p.status === 'done' ? 'Undo' : 'Mark as done'}</button>
                )}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}
