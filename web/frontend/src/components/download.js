import api from '../api'

// Downloads a file through the authenticated axios client (so the Bearer token
// is sent) and triggers a browser "save as" via a temporary object URL.
export async function downloadBlob(url, filename) {
  const { data } = await api.get(url, { responseType: 'blob' })
  const objectUrl = window.URL.createObjectURL(data)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(objectUrl)
}
