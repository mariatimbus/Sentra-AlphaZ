import { describe, expect, it } from 'vitest'
import { initialState, reducer, type State } from '../store'
import { alarmFor } from './model'

const NOW = Date.parse('2026-12-09T20:00:00Z')

const start = () => initialState(NOW)
const who = (s: State, name: string) => s.staff.find((p) => p.display_name.startsWith(name))!.id
const as = (s: State, name: string) => reducer(s, { type: 'red_as', staffId: who(s, name) })
const main = (s: State) => s.staff.find((p) => p.display_name.startsWith('Matei'))!.location.zone_id!
const raise = (s: State) => reducer(s, { type: 'red_raise', id: 'c1', zoneId: main(s), reason: ' crush ', at: NOW })

describe('red card', () => {
  it('alerts the stage crew and area security, and stops on three different voting roles', () => {
    let s = raise(start()) // the commander raises; that is vote 1
    const c = () => s.redCards[0]
    const names = c().recipient_ids.map((id) => s.staff.find((p) => p.id === id)!.display_name.split(' ')[0])
    expect(names).toEqual(expect.arrayContaining(['Matei', 'Sara', 'Victor', 'Oana', 'Ilinca', 'Dragos', 'Dana']))
    expect(names).not.toContain('Carmen') // the raiser
    expect(names).not.toContain('Andrei') // security elsewhere
    expect(c().reason).toBe('crush')

    s = as(s, 'Sara')
    expect(alarmFor(s.redCards, s.redAs, NOW, [])?.kind).toBe('raised')
    s = reducer(s, { type: 'red_receipt', cardId: 'c1', at: NOW })
    s = reducer(s, { type: 'red_vote', cardId: 'c1', at: NOW }) // sound does not vote
    expect(c().votes).toHaveLength(1)
    expect(alarmFor(s.redCards, s.redAs, NOW, [])).toBeNull()

    for (const n of ['Matei', 'Matei', 'Ilinca']) s = reducer(as(s, n), { type: 'red_vote', cardId: 'c1', at: NOW })
    expect(c().status).toBe('stopped')
    expect(c().votes.map((v) => v.role)).toEqual(['commander', 'stage_manager', 'safety_officer'])
    expect(alarmFor(s.redCards, who(s, 'Sara'), NOW + 1000, [])?.kind).toBe('stopped')
    expect(alarmFor(s.redCards, who(s, 'Sara'), NOW + 1000, ['c1'])).toBeNull()
  })

  it('refuses other roles, a second open card on a stage and a stand-down without a reason', () => {
    let s = raise(as(start(), 'Sara'))
    expect(s.redCards).toHaveLength(0)
    s = raise(as(s, 'Matei'))
    expect(raise(as(s, 'Carmen')).redCards).toHaveLength(1)
    s = as(s, 'Ilinca')
    expect(reducer(s, { type: 'red_stand_down', cardId: 'c1', reason: 'x', at: NOW }).redCards[0].status).toBe('raised') // not the raiser
    s = as(s, 'Carmen')
    expect(reducer(s, { type: 'red_stand_down', cardId: 'c1', reason: ' ', at: NOW }).redCards[0].status).toBe('raised')
    expect(reducer(s, { type: 'red_stand_down', cardId: 'c1', reason: 'false alarm', at: NOW }).redCards[0].status).toBe('stood_down')
  })
})
