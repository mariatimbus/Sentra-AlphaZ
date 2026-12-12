import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined
const key = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined

/** null until apps/web/.env has the project URL and anon key */
export const supabase = url && key ? createClient(url, key) : null

/** Local preview without Supabase: a token minted by backend/sim (dev server only, never in a build) */
export const devToken = import.meta.env.DEV ? (import.meta.env.VITE_DEV_TOKEN as string | undefined) || null : null

export type AppRole = 'admin' | 'volunteer'
export interface Profile { id: string; email: string; display_name: string; role: AppRole }
