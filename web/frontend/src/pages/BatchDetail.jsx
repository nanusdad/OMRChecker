import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import api from '../api'
import StatusBadge from '../components/StatusBadge.jsx'
import { downloadBlob } from '../components/download.js'

const ACTIVE = ['pending', 'queued', 'processing']

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function BatchDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [batch, setBatch] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(`/batches/${id}`)
      setBatch(data)
    } catch (err) {
      setError(err.response?.data?.detail || 'Batch not found')
    }
  }, [id])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (!batch || !ACTIVE.includes(batch.status)) return undefined
    const timer = setInterval(load, 3000)
    return () => clearInterval(timer)
  }, [batch, load])

  const remove = async () => {
    if (!window.confirm('Delete this batch and all its files?')) return
    await api.delete(`/batches/${id}`)
    navigate('/')
  }

  if (error) {
    return (
      <div className="card">
        <p className="error">{error}</p>
        <Link className="link" to="/">
          ← Back to batches
        </Link>
      </div>
    )
  }

  if (!batch) return <div className="center muted">Loading…</div>

  const files = batch.result_files || []

  return (
    <div className="stack">
      <Link className="link" to="/">
        ← Back to batches
      </Link>

      <section className="card">
        <div className="row-between">
          <h2>{batch.name}</h2>
          <StatusBadge status={batch.status} />
        </div>
        <dl className="meta">
          <div>
            <dt>Images</dt>
            <dd>{batch.image_count}</dd>
          </div>
          <div>
            <dt>Created</dt>
            <dd>{new Date(batch.created_at).toLocaleString()}</dd>
          </div>
          <div>
            <dt>Updated</dt>
            <dd>{new Date(batch.updated_at).toLocaleString()}</dd>
          </div>
        </dl>

        {ACTIVE.includes(batch.status) && (
          <p className="muted">Processing… this page refreshes automatically.</p>
        )}
        {batch.status === 'failed' && batch.error && (
          <pre className="log error-log">{batch.error}</pre>
        )}

        <div className="actions">
          {batch.status === 'completed' && files.length > 0 && (
            <button
              className="btn"
              onClick={() =>
                downloadBlob(`/batches/${id}/download`, `${batch.name}_results.zip`)
              }
            >
              Download all (.zip)
            </button>
          )}
          <button className="btn danger" onClick={remove}>
            Delete batch
          </button>
        </div>
      </section>

      <section className="card">
        <h2>Result files</h2>
        {files.length === 0 ? (
          <p className="muted">
            {batch.status === 'completed'
              ? 'No CSV files were generated.'
              : 'Results will appear here once processing completes.'}
          </p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>File</th>
                <th>Size</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.name}>
                  <td>{f.name}</td>
                  <td className="muted">{formatSize(f.size)}</td>
                  <td>
                    <button
                      className="link"
                      onClick={() =>
                        downloadBlob(
                          `/batches/${id}/files/${f.name}`,
                          f.name.split('/').pop()
                        )
                      }
                    >
                      Download
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}
