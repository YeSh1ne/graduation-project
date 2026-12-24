import { buildQuery, request } from './client'

export const skillsApi = {
  list: (params = {}) => request(`/skills${buildQuery(params)}`),
  packages: () => request('/skills/packages'),
  install: (file) => {
    const form = new FormData()
    form.append('file', file)
    return request('/skills/install', { method: 'POST', body: form })
  },
  enable: (skillId) =>
    request(`/skills/${encodeURIComponent(skillId)}/enable`, { method: 'POST' }),
  disable: (skillId) =>
    request(`/skills/${encodeURIComponent(skillId)}/disable`, { method: 'POST' }),
  versions: (skillId) =>
    request(`/skills/${encodeURIComponent(skillId)}/versions`),
  activateVersion: (skillId, version) =>
    request(
      `/skills/${encodeURIComponent(skillId)}/versions/${encodeURIComponent(version)}/activate`,
      { method: 'POST' },
    ),
  removePackage: (skillId) =>
    request(`/skills/${encodeURIComponent(skillId)}/package`, { method: 'DELETE' }),
  permissions: () => request('/skills/permissions'),
  updateRolePermissions: (role, permissions) =>
    request(`/skills/roles/${encodeURIComponent(role)}/permissions`, {
      method: 'PUT',
      body: { permissions },
    }),
}