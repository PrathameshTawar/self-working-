import { useEffect, useState } from 'react'

interface SystemStatus {
  kill_switch: boolean
  paused_reason: string
  counts: {
    contacts: number
    opportunities: number
    pending_approvals: number
    audit_events: number
  }
}

interface QualityMetrics {
  approval_enforcement_pct: number
  duplicate_actions_count: number
  external_action_audit_coverage_pct: number
  total_approvals_tracked: number
  total_audit_events: number
}

interface Approval {
  id: number
  entity_type: string
  entity_id: number
  title: string
  summary: string
  status: string
}

interface Opportunity {
  id: number
  title: string
  company: string
  location: string
  location_tier: string
  compensation_lpa: number
  fit_score: number
  status: string
}

interface AuditEvent {
  id: number
  event_type: string
  actor: string
  entity_type: string
  entity_id: string
  created_at: string
}

interface EmailDraft {
  id: number
  contact_id: number
  subject: string
  status: string
  checker_passed: boolean
  provider_message_id: string
}

export default function App() {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [metrics, setMetrics] = useState<QualityMetrics | null>(null)
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [opps, setOpps] = useState<Opportunity[]>([])
  const [emails, setEmails] = useState<EmailDraft[]>([])
  const [audit, setAudit] = useState<AuditEvent[]>([])
  const [error, setError] = useState('')

  const refresh = async () => {
    try {
      const [sRes, mRes, aRes, oRes, eRes, auRes] = await Promise.all([
        fetch('/api/v1/system/status'),
        fetch('/api/v1/system/quality-metrics'),
        fetch('/api/v1/approvals?status_filter=PENDING'),
        fetch('/api/v1/opportunities'),
        fetch('/api/v1/emails'),
        fetch('/api/v1/audit?limit=15'),
      ])
      if (!sRes.ok) throw new Error(`API error (${sRes.status})`)
      setStatus(await sRes.json())
      setMetrics(await mRes.json())
      setApprovals(await aRes.json())
      setOpps(await oRes.json())
      setEmails(await eRes.json())
      setAudit(await auRes.json())
      setError('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load dashboard data')
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  const toggleKillSwitch = async () => {
    if (!status) return
    const endpoint = status.kill_switch ? '/api/v1/system/resume' : '/api/v1/system/stop'
    await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason: 'Dashboard toggle' }),
    })
    refresh()
  }

  const decideApproval = async (id: number, decision: 'APPROVED' | 'REJECTED') => {
    await fetch(`/api/v1/approvals/${id}/decide`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision, reviewer: 'pratham', reason: `Dashboard ${decision}` }),
    })
    refresh()
  }

  return (
    <div style={{ maxWidth: 1100, margin: '0 auto', padding: '24px 16px' }}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>CareerOS v1.1 — Control Plane</h1>
          <p style={{ margin: '4px 0 0', color: '#94a3b8', fontSize: 14 }}>
            Pune-first · India relocation OK · International remote · Reliability-first
          </p>
        </div>
        <button
          onClick={toggleKillSwitch}
          style={{
            padding: '10px 18px',
            borderRadius: 8,
            border: 'none',
            fontWeight: 700,
            cursor: 'pointer',
            background: status?.kill_switch ? '#16a34a' : '#dc2626',
            color: '#fff',
          }}
        >
          {status?.kill_switch ? 'RESUME SYSTEM' : 'EMERGENCY STOP'}
        </button>
      </header>

      {error && (
        <div style={{ background: '#7f1d1d', padding: 12, borderRadius: 8, marginBottom: 16 }}>
          Backend unreachable: {error}
        </div>
      )}

      {metrics && (
        <section style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 24 }}>
          <Card label="Approval Enforcement" value={`${metrics.approval_enforcement_pct}%`} />
          <Card label="Duplicate Actions" value={String(metrics.duplicate_actions_count)} />
          <Card label="Audit Coverage" value={`${metrics.external_action_audit_coverage_pct}%`} />
          <Card label="Kill Switch" value={status?.kill_switch ? 'STOPPED' : 'ACTIVE'} />
        </section>
      )}

      <section style={{ background: '#111827', padding: 16, borderRadius: 10, marginBottom: 20 }}>
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Pending Approvals ({approvals.length})</h2>
        {approvals.length === 0 ? (
          <p style={{ color: '#94a3b8' }}>No pending approvals.</p>
        ) : (
          approvals.map((a) => (
            <div key={a.id} style={{ borderTop: '1px solid #1f2937', padding: '12px 0', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <strong>{a.title}</strong> <span style={{ color: '#94a3b8', fontSize: 12 }}>({a.entity_type} #{a.entity_id})</span>
                <div style={{ color: '#cbd5e1', fontSize: 14 }}>{a.summary}</div>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <button onClick={() => decideApproval(a.id, 'APPROVED')} style={{ background: '#2563eb', color: '#fff', border: 'none', padding: '6px 12px', borderRadius: 6, cursor: 'pointer' }}>Approve</button>
                <button onClick={() => decideApproval(a.id, 'REJECTED')} style={{ background: '#475569', color: '#fff', border: 'none', padding: '6px 12px', borderRadius: 6, cursor: 'pointer' }}>Reject</button>
              </div>
            </div>
          ))
        )}
      </section>

      <section style={{ background: '#111827', padding: 16, borderRadius: 10, marginBottom: 20 }}>
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Opportunities ({opps.length})</h2>
        {opps.length === 0 ? (
          <p style={{ color: '#94a3b8' }}>No opportunities tracked yet.</p>
        ) : (
          opps.map((o) => (
            <div key={o.id} style={{ borderTop: '1px solid #1f2937', padding: '8px 0', display: 'flex', justifyContent: 'space-between' }}>
              <span><strong>{o.title}</strong> @ {o.company} ({o.location || o.location_tier})</span>
              <span style={{ color: '#38bdf8' }}>{o.status} · Score {o.fit_score}</span>
            </div>
          ))
        )}
      </section>

      <section style={{ background: '#111827', padding: 16, borderRadius: 10, marginBottom: 20 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <h2 style={{ margin: 0, fontSize: 18 }}>Email Outreach Pipeline ({emails.length})</h2>
          <div style={{ display: 'flex', gap: 8 }}>
            <button onClick={async () => { await fetch('/api/v1/emails/prepare', { method: 'POST' }); refresh() }} style={{ background: '#0284c7', color: '#fff', border: 'none', padding: '6px 12px', borderRadius: 6, cursor: 'pointer' }}>Prepare Outreach</button>
            <button onClick={async () => { await fetch('/api/v1/emails/send-approved', { method: 'POST' }); refresh() }} style={{ background: '#16a34a', color: '#fff', border: 'none', padding: '6px 12px', borderRadius: 6, cursor: 'pointer' }}>Send Approved</button>
          </div>
        </div>
        {emails.length === 0 ? (
          <p style={{ color: '#94a3b8' }}>No email drafts prepared yet.</p>
        ) : (
          emails.map((em) => (
            <div key={em.id} style={{ borderTop: '1px solid #1f2937', padding: '8px 0', display: 'flex', justifyContent: 'space-between' }}>
              <span>#{em.id} · {em.subject}</span>
              <span style={{ color: '#38bdf8' }}>{em.status}{em.provider_message_id ? ` (${em.provider_message_id})` : ''}</span>
            </div>
          ))
        )}
      </section>

      <section style={{ background: '#111827', padding: 16, borderRadius: 10 }}>
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Recent Audit Events ({audit.length})</h2>
        {audit.map((ev) => (
          <div key={ev.id} style={{ borderTop: '1px solid #1f2937', padding: '6px 0', fontSize: 13, color: '#94a3b8' }}>
            [{ev.created_at}] <strong>{ev.event_type}</strong> by {ev.actor} ({ev.entity_type} {ev.entity_id})
          </div>
        ))}
      </section>
    </div>
  )
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ background: '#111827', padding: 14, borderRadius: 10, border: '1px solid #1f2937' }}>
      <div style={{ fontSize: 12, color: '#94a3b8' }}>{label}</div>
      <div style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>{value}</div>
    </div>
  )
}
