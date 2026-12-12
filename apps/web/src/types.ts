// Mirrors shared/contracts/*.schema.json (v0.1). Keep in sync with the contracts, not the other way round.

export type Category = 'medical' | 'security' | 'fire_safety' | 'crowd' | 'infrastructure' | 'logistics' | 'other'
export type Priority = 'critical' | 'urgent' | 'normal' | 'low'
export type IncidentStatus =
  | 'reported' | 'reviewed' | 'assigned' | 'acknowledged' | 'in_progress' | 'escalated' | 'resolved' | 'cancelled'
export type StaffStatus = 'available' | 'busy' | 'offline_unknown' | 'off_duty'
export type Role =
  | 'staff' | 'medical_responder' | 'security_responder' | 'fire_safety' | 'logistics' | 'supervisor' | 'commander' | 'administrator'
  | 'stage_manager' | 'sound_engineer' | 'lighting_operator' | 'screen_operator' | 'safety_officer' | 'security_chief'

/** Digital red card, as the hub sends it (backend Services/RedCards.cs). */
export interface RedCard {
  id: string; event_id: string; zone_id: string; reason: string | null
  raised_by: string; raised_at: string
  status: 'raised' | 'stopped' | 'stood_down'; decided_at: string | null; stand_down_reason: string | null
  recipient_ids: string[]
  receipts: { staff_id: string; at: string }[]
  votes: { staff_id: string; role: Role; at: string }[]
}

export interface Location {
  zone_id: string | null
  coordinates: { latitude: number; longitude: number } | null
  observed_at: string
  accuracy_m: number | null
  source: 'gps' | 'manual' | 'qr' | 'unknown' // qr: the person scanned a zone code
}

export interface Incident {
  id: string
  event_id: string
  category: Category
  priority: Priority
  description: string
  location: Location
  status: IncidentStatus
  reporter_id: string
  assignee_id: string | null
  source_message_id: string | null
  created_at: string
  updated_at: string
  version: number
}

export interface Staff {
  id: string
  event_id: string
  display_name: string
  roles: Role[]
  qualifications: string[]
  status: StaffStatus
  location: Location
  version: number
}

export interface AiAnalysis {
  id: string
  event_id: string
  source_message_id: string
  is_incident: boolean
  category: Category | null
  priority_suggestion: Priority | null
  reported_location: string | null
  recommended_department: string | null
  missing_fields: string[]
  explanation: string
  confidence: number | null
  requires_human_review: boolean
  model_version: string
  created_at: string
}

export interface CrowdForecast {
  event_id: string
  zone_id: string
  observed_at: string
  target_at: string
  horizon_minutes: 5 | 10 | 15
  estimated_count: number | null
  capacity: number
  uncertainty: number | null
  source: 'synthetic' | 'staff_observation' | 'access_counter' | 'authorized_sensor'
  quality: 'known' | 'stale' | 'unknown'
  model_version: string
  simulation: boolean
}

// UI-only: not part of the shared contracts.
export interface TimelineEntry {
  id: string
  incident_id: string
  at: string
  kind: 'delivery' | 'ai' | 'human' | 'field' | 'system'
  label: string
}

// shared/contracts/message.schema.json: exactly one of channel_id / recipient_id is set
export type DeliveryState = 'queued' | 'relayed' | 'delivered' | 'read' | 'expired' | 'failed'
export interface Message {
  id: string
  event_id: string
  sender_id: string
  channel_id: string | null
  recipient_id: string | null
  body: string
  priority: Priority
  created_at: string
  expires_at: string
  delivery_state: DeliveryState
}
