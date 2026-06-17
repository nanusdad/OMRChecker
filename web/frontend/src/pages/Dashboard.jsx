import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import StatusBadge from '../components/StatusBadge.jsx'

const ACTIVE = ['pending', 'queued', 'processing']

export default function Dashboard() {
  const [batches, setBatches] = useState([])
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const formRef = useRef(null)

  const load = useCallback(async () => {
    const { data } = await api.get('/batches')
    setBatches(data)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  // Poll while any batch is still being processed.
  useEffect(() => {
    const active = batches.some((b) => ACTIVE.includes(b.status))
    if (!active) return undefined
    const timer = setInterval(load, 3000)
    return () => clearInterval(timer)
  }, [batches, load])

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    const form = e.target
    const images = form.images.files
    const template = form.template.files[0]
    const config = form.config.files[0]
    const evaluation = form.evaluation.files[0]
    const assets = form.assets.files

    if (!template) {
      setError('A template.json file is required')
      return
    }
    if (!images.length) {
      setError('Select at least one image')
      return
    }

    const fd = new FormData()
    fd.append('name', name || 'Untitled batch')
    for (const img of images) fd.append('images', img)
    fd.append('template', template)
    if (config) fd.append('config', config)
    if (evaluation) fd.append('evaluation', evaluation)
    for (const a of assets) fd.append('assets', a)

    setBusy(true)
    try {
      await api.post('/batches', fd)
      setName('')
      formRef.current?.reset()
      await load()
    } catch (err) {
      setError(err.response?.data?.detail || 'Upload failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>New batch</h2>
        <form ref={formRef} onSubmit={submit} className="upload-form">
          <label>
            Batch name
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Midterm Section A"
            />
          </label>
          <label>
            Scanned images <span className="muted">(png / jpg / jpeg)</span>
            <input type="file" name="images" accept=".png,.jpg,.jpeg" multiple />
          </label>
          <div className="grid-3">
            <label>
              template.json <span className="req">required</span>
              <input type="file" name="template" accept=".json" />
            </label>
            <label>
              config.json <span className="muted">optional</span>
              <input type="file" name="config" accept=".json" />
            </label>
            <label>
              evaluation.json <span className="muted">optional</span>
              <input type="file" name="evaluation" accept=".json" />
            </label>
          </div>
          <label>
            Asset files <span className="muted">(optional — marker / reference
            images for alignment preprocessors)</span>
            <input
              type="file"
              name="assets"
              accept=".png,.jpg,.jpeg"
              multiple
            />
          </label>
          {error && <p className="error">{error}</p>}
          <button className="btn" disabled={busy}>
            {busy ? 'Uploading…' : 'Upload & queue'}
          </button>
        </form>
      </section>

      <section className="card">
        <h2>Your batches</h2>
        {batches.length === 0 ? (
          <p className="muted">No batches yet. Upload one above to get started.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th>Images</th>
                <th>Results</th>
                <th>Created</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => (
                <tr key={b.id}>
                  <td>{b.name}</td>
                  <td>
                    <StatusBadge status={b.status} />
                  </td>
                  <td>{b.image_count}</td>
                  <td>{b.result_files?.length || 0}</td>
                  <td className="muted">
                    {new Date(b.created_at).toLocaleString()}
                  </td>
                  <td>
                    <Link className="link" to={`/batches/${b.id}`}>
                      Open
                    </Link>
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
