// Palette taken from beach-please.ro (--bp-* custom properties). Shared by CSS and the 3D scene.
import type { Category, IncidentStatus, Priority, Role, StaffStatus } from './types'

export const C = {
  bg: '#050505',
  surface: '#0c0d0c',
  surface2: '#161816',
  surface3: '#232523',
  green: '#00ff00',
  magenta: '#e24cf8',
  gold: '#ffc94d',
  red: '#ff453a',
  white: '#ffffff',
  label2: '#ffffffa8',
  label3: '#ffffff7a',
  unknown: '#8b908b',
}

export const PRIORITY_COLOR: Record<Priority, string> = { critical: C.red, urgent: C.gold, normal: '#e8ece8', low: '#8a8f8a' }
export const STAFF_COLOR: Record<StaffStatus, string> = { available: C.green, busy: C.white, offline_unknown: C.unknown, off_duty: '#3a3d3a' }
export const CATEGORY_LABEL: Record<Category, string> = {
  medical: 'Medical', security: 'Security', fire_safety: 'Fire & safety', crowd: 'Crowd',
  infrastructure: 'Infrastructure', logistics: 'Logistics', other: 'Other',
}

export const STATUS_LABEL: Record<IncidentStatus, string> = {
  reported: 'Reported', reviewed: 'Reviewed', assigned: 'Assigned', acknowledged: 'Acknowledged',
  in_progress: 'In progress', escalated: 'Escalated', resolved: 'Resolved', cancelled: 'Cancelled',
}
export const ROLE_LABEL: Record<Role, string> = {
  staff: 'Staff', medical_responder: 'Medical', security_responder: 'Security', fire_safety: 'Fire & safety',
  logistics: 'Logistics', supervisor: 'Supervisor', commander: 'Commander', administrator: 'Administrator', stage_manager: 'Stage manager', sound_engineer: 'Sound',
  lighting_operator: 'Lights', screen_operator: 'Screens', safety_officer: 'Safety officer', security_chief: 'Security chief',
}
export const ROLE_COLOR: Partial<Record<Role, string>> = {
  medical_responder: '#ff6b81', security_responder: '#64d2ff', fire_safety: '#ff9f0a', logistics: '#ffc94d', supervisor: '#00ff00',
}
export const STAFF_STATUS_LABEL: Record<StaffStatus, string> = { available: 'Available', busy: 'Busy', offline_unknown: 'No signal', off_duty: 'Off duty' }
