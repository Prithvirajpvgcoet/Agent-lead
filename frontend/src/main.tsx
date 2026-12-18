import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { computeAnalysisDiff, SAMPLE_PRESETS, SamplePreset } from './presets';
import './style.css';

const STAGES = ['new', 'contacted', 'qualified', 'touring', 'archived'] as const;

function HighlightedSource({ text, quote }: { text: string; quote: string }) {
  if (!quote) return <p className="source-text">{text}</p>;
  const idx = text.toLowerCase().indexOf(quote.toLowerCase());
  if (idx === -1) return <p className="source-text">{text}</p>;
  const before = text.slice(0, idx);
  const match = text.slice(idx, idx + quote.length);
  const after = text.slice(idx + quote.length);
  return (
    <p className="source-text">
      {before}
      <mark className="evidence-highlight">{match}</mark>
      {after}
    </p>
  );
}

function App() {
  const [activeTab, setActiveTab] = useState<'pipeline' | 'markets'>('pipeline');
  const [towns, setTowns] = useState<any[]>([]);
  const [simBudget, setSimBudget] = useState<number>(550000);
  const [simType, setSimType] = useState<'zhvi_all' | 'zhvi_single_family' | 'zhvi_condo_coop'>('zhvi_all');
  const [simRegion, setSimRegion] = useState<string>('all');
  const [leads, setLeads] = useState<any[]>([]);
  const [stageFilter, setStageFilter] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [sortBy, setSortBy] = useState<'newest' | 'score_desc' | 'score_asc' | 'name_asc'>('newest');
  const [selectedLead, setSelectedLead] = useState<any>(null);
  const [leadAnalyses, setLeadAnalyses] = useState<any[]>([]);
  const [analysis, setAnalysis] = useState<any>(null);
  const [analysisEdits, setAnalysisEdits] = useState<any[]>([]);
  const [highlightedQuote, setHighlightedQuote] = useState<string>('');
  const [text, setText] = useState('');
  const [name, setName] = useState('');
  const [sourceType, setSourceType] = useState('chat');
  const [dragActive, setDragActive] = useState(false);
  const [requestError, setRequestError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [progressSteps, setProgressSteps] = useState<{ node: string; status: string }[]>([]);
  const [copiedKey, setCopiedKey] = useState<string>('');

  const [profileForm, setProfileForm] = useState<any>(null);
  const [emailForm, setEmailForm] = useState<any>(null);
  const [briefForm, setBriefForm] = useState<any>(null);

  async function refreshLeads() {
    const res = await fetch('/api/leads');
    if (!res.ok) throw new Error('Could not load saved leads.');
    const data = await res.json();
    setLeads(data);
    return data;
  }

  useEffect(() => {
    refreshLeads().catch(() => setRequestError('Could not load saved leads.'));
    fetch('/api/towns')
      .then(r => (r.ok ? r.json() : []))
      .then(setTowns)
      .catch(() => {});
  }, []);

  async function loadEdits(analysisId: number | null) {
    if (!analysisId) {
      setAnalysisEdits([]);
      return;
    }
    try {
      const res = await fetch(`/api/analyses/${analysisId}/edits`);
      if (res.ok) setAnalysisEdits(await res.json());
    } catch {
      setAnalysisEdits([]);
    }
  }

  function syncForms(item: any) {
    setHighlightedQuote('');
    if (!item) {
      setProfileForm(null);
      setEmailForm(null);
      setBriefForm(null);
      setAnalysisEdits([]);
      return;
    }
    loadEdits(item.id);
    setProfileForm({
      budget_max: item.profile?.budget_max ?? '',
      bedrooms: item.profile?.bedrooms ?? '',
      bathrooms: item.profile?.bathrooms ?? '',
      property_type: item.profile?.property_type ?? '',
      timeline: item.profile?.timeline ?? '',
      financing_status: item.profile?.financing_status ?? '',
      commute: item.profile?.commute ?? '',
    });
    setEmailForm(item.email ? { ...item.email } : null);
    setBriefForm(item.brief ? { ...item.brief } : null);
  }

  async function selectLead(lead: any) {
    setSelectedLead(lead);
    setName(lead.name);
    setRequestError('');
    setStatusMessage('');
    try {
      const res = await fetch(`/api/leads/${lead.id}/analyses`);
      if (!res.ok) throw new Error('Could not load saved analyses.');
      const items = await res.json();
      setLeadAnalyses(items);
      const latest = items[0] || null;
      setAnalysis(latest);
      syncForms(latest);
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Could not load lead details.');
    }
  }

  function startNewLead() {
    setSelectedLead(null);
    setLeadAnalyses([]);
    setAnalysis(null);
    setName('');
    setText('');
    setRequestError('');
    setStatusMessage('');
    syncForms(null);
  }

  function applyPreset(preset: SamplePreset) {
    if (!selectedLead) setName(preset.name);
    setSourceType(preset.sourceType);
    setText(preset.text);
    setRequestError('');
    setStatusMessage(`Loaded "${preset.label}" preset.`);
  }

  async function handleFileDrop(event: React.DragEvent<HTMLTextAreaElement>) {
    event.preventDefault();
    setDragActive(false);
    const file = event.dataTransfer.files?.[0];
    if (!file) return;
    if (!/\.(txt|eml|md)$/i.test(file.name)) {
      setRequestError('Drop a .txt, .eml, or .md file.');
      return;
    }
    const content = await file.text();
    setText(content.slice(0, 30000));
    setStatusMessage(`Loaded "${file.name}".`);
  }

  async function runAnalysis() {
    if (!text.trim() || busy) return;
    setBusy(true);
    setRequestError('');
    setStatusMessage('');
    setProgressSteps([{ node: 'queued', status: 'running' }]);
    try {
      let targetLead = selectedLead;
      if (!targetLead) {
        const leadRes = await fetch('/api/leads', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: name.trim() || 'New buyer' }),
        });
        if (!leadRes.ok) throw new Error('Could not create the lead.');
        targetLead = await leadRes.json();
        setSelectedLead(targetLead);
      }

      const res = await fetch(`/api/leads/${targetLead.id}/analyze/async`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: targetLead.name || name.trim() || 'New buyer',
          raw_text: text,
          source_type: sourceType,
        }),
      });
      if (res.status === 429) {
        throw new Error('Too many analysis requests. Please wait a moment and try again.');
      }
      if (!res.ok) throw new Error('The analysis request failed.');
      const queued = await res.json();

      await new Promise<void>((resolve) => {
        const source = new EventSource(`/api/analyses/${queued.id}/stream`);
        source.onmessage = (msg) => {
          try {
            const payload = JSON.parse(msg.data);
            setProgressSteps(prev => {
              const filtered = prev.filter(s => s.node !== payload.node && s.node !== 'queued');
              return [...filtered, { node: payload.node, status: payload.status }];
            });
            if (payload.event === 'analysis_completed') {
              source.close();
              resolve();
            }
          } catch {
            // ignore malformed SSE chunk
          }
        };
        source.onerror = () => {
          source.close();
          resolve();
        };
      });

      const finalRes = await fetch(`/api/analyses/${queued.id}`);
      if (!finalRes.ok) throw new Error('Could not retrieve completed analysis.');
      const saved = await finalRes.json();
      setAnalysis(saved);
      syncForms(saved);
      const updatedLeads = await refreshLeads();
      const refreshedLead = updatedLeads.find((l: any) => l.id === targetLead.id) || targetLead;
      setSelectedLead(refreshedLead);
      const histRes = await fetch(`/api/leads/${targetLead.id}/analyses`);
      if (histRes.ok) setLeadAnalyses(await histRes.json());
    } catch (error) {
      setRequestError(error instanceof Error ? error.message : 'The request failed.');
    } finally {
      setBusy(false);
      setProgressSteps([]);
    }
  }

  async function updateStage(leadId: number, stage: string) {
    setRequestError('');
    setStatusMessage('');
    try {
      const res = await fetch(`/api/leads/${leadId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stage }),
      });
      if (!res.ok) throw new Error('Could not update lead stage.');
      const updated = await res.json();
      setSelectedLead(updated);
      await refreshLeads();
      setStatusMessage(`Stage updated to "${stage}".`);
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Stage update failed.');
    }
  }

  async function exportCrm(leadId: number) {
    setRequestError('');
    setStatusMessage('');
    try {
      const qs = analysis ? `?analysis_id=${analysis.id}` : '';
      const res = await fetch(`/api/leads/${leadId}/export-crm${qs}`, { method: 'POST' });
      if (!res.ok) throw new Error('CRM export failed.');
      const data = await res.json();
      setStatusMessage(
        data.delivered
          ? `Exported lead #${leadId} to CRM webhook (HTTP ${data.status_code}).`
          : `CRM export payload prepared in preview mode (configure CRM_WEBHOOK_URL to deliver).`
      );
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'CRM export failed.');
    }
  }

  async function removeLead(leadId: number) {
    if (!window.confirm('Delete this lead and all of its saved analyses?')) return;
    setRequestError('');
    setStatusMessage('');
    try {
      const res = await fetch(`/api/leads/${leadId}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Could not delete lead.');
      if (selectedLead?.id === leadId) startNewLead();
      await refreshLeads();
      setStatusMessage('Lead deleted.');
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Delete failed.');
    }
  }

  async function saveEdits(options: { recompute?: boolean; approve?: boolean } = {}) {
    if (!analysis) return;
    setBusy(true);
    setRequestError('');
    setStatusMessage('');
    try {
      const payload: any = {};
      if (options.recompute && profileForm) {
        payload.profile = {
          ...analysis.profile,
          budget_max: profileForm.budget_max === '' ? null : Number(profileForm.budget_max),
          bedrooms: profileForm.bedrooms === '' ? null : Number(profileForm.bedrooms),
          bathrooms: profileForm.bathrooms === '' ? null : Number(profileForm.bathrooms),
          property_type: profileForm.property_type || null,
          timeline: profileForm.timeline || null,
          financing_status: profileForm.financing_status || null,
          commute: profileForm.commute || null,
        };
        payload.recompute = true;
      } else {
        if (emailForm) payload.email = emailForm;
        if (briefForm) payload.brief = briefForm;
        if (options.approve) payload.review_status = 'approved';
      }

      const res = await fetch(`/api/analyses/${analysis.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error('Could not save changes.');
      const updated = await res.json();
      setAnalysis(updated);
      syncForms(updated);
      await refreshLeads();
      if (selectedLead) {
        const histRes = await fetch(`/api/leads/${selectedLead.id}/analyses`);
        if (histRes.ok) setLeadAnalyses(await histRes.json());
      }
      setStatusMessage(
        options.recompute
          ? 'Profile saved and score/matches recomputed.'
          : options.approve
            ? 'Drafts approved and saved.'
            : 'Draft edits saved.'
      );
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Save failed.');
    } finally {
      setBusy(false);
    }
  }

  async function copyText(key: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(''), 2000);
    } catch {
      setRequestError('Clipboard access was denied.');
    }
  }

  const normalizedQuery = searchQuery.trim().toLowerCase();
  const filteredLeads = leads
    .filter(l => (stageFilter === 'all' ? true : l.stage === stageFilter))
    .filter(l =>
      !normalizedQuery
        ? true
        : l.name.toLowerCase().includes(normalizedQuery) ||
          (l.top_town || '').toLowerCase().includes(normalizedQuery) ||
          (l.tier || '').toLowerCase().includes(normalizedQuery)
    )
    .sort((a, b) => {
      if (sortBy === 'score_desc') return (b.score ?? -1) - (a.score ?? -1);
      if (sortBy === 'score_asc') return (a.score ?? 999) - (b.score ?? 999);
      if (sortBy === 'name_asc') return a.name.localeCompare(b.name);
      return b.id - a.id;
    });

  const evidenceEntries = analysis?.profile?.evidence ? Object.entries(analysis.profile.evidence) : [];
  const currentIdx = leadAnalyses.findIndex(item => item.id === analysis?.id);
  const previousAnalysis = currentIdx >= 0 && currentIdx + 1 < leadAnalyses.length ? leadAnalyses[currentIdx + 1] : null;
  const diffItems = computeAnalysisDiff(analysis, previousAnalysis);
  const mailtoHref = emailForm
    ? `mailto:?subject=${encodeURIComponent(emailForm.subject || '')}&body=${encodeURIComponent(emailForm.body || '')}`
    : '#';

  const resultPanel = analysis?.status === 'failed' ? (
    <div className="panel result result-state error-state">
      <p className="eyebrow">ANALYSIS FAILED</p><h2>Extraction could not be completed</h2>
      <p>{analysis.errors?.[0]?.message || 'The provider returned an error.'}</p>
      <small>{analysis.errors?.[0]?.retryable ? 'This can be retried.' : 'Check the provider configuration before retrying.'}</small>
    </div>
  ) : analysis?.status === 'needs_more_info' ? (
    <div className="panel result result-state info-state">
      <p className="eyebrow">MORE INFORMATION NEEDED</p><h2>No score or town fit was generated</h2>
      <p>The conversation does not yet contain enough buyer facts. Ask:</p>
      <ul>{analysis.clarifying_questions?.map((question: string) => <li key={question}>{question}</li>)}</ul>
    </div>
  ) : analysis?.status === 'complete' ? (
    <div className="panel result">
      <div className="result-top">
        <div>
          <p className="eyebrow">
            ANALYSIS #{analysis.id} · {analysis.provider.toUpperCase()} · REVIEW: {analysis.review_status.toUpperCase()}
          </p>
          <h2>
            {selectedLead?.name || name || 'New buyer'}{' '}
            <span className={'tier ' + analysis.score.tier}>{analysis.score.tier}</span>
          </h2>
          <p className="sub">Score {analysis.score.score}/100 · {analysis.brief?.summary}</p>
        </div>
        <div className="score-ring">{analysis.score.score}<small>/100</small></div>
      </div>

      {diffItems.length > 0 && (
        <div className="diff-banner">
          <span className="eyebrow" style={{ margin: 0 }}>CHANGES SINCE #{previousAnalysis.id}:</span>
          {diffItems.map(item => <span key={item} className="diff-chip">{item}</span>)}
        </div>
      )}

      {analysis.stale_sections?.length > 0 && (
        <div className="info-state" style={{ marginTop: 14, padding: 12, borderRadius: 8 }}>
          <strong>Stale sections:</strong> {analysis.stale_sections.join(', ')}. Save & Recompute to refresh.
        </div>
      )}

      {analysis.errors?.length > 0 && (
        <div className="error-state" style={{ marginTop: 14, padding: 12, borderRadius: 8 }}>
          <strong>Drafting fallback notice:</strong> {analysis.errors[0].message}
        </div>
      )}

      {analysis.guardrail_warnings?.length > 0 && (
        <div className="error-state" style={{ marginTop: 14, padding: 12, borderRadius: 8 }}>
          <p className="eyebrow">COMPLIANCE & GUARDRAIL WARNINGS</p>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {analysis.guardrail_warnings.map((w: string) => <li key={w}>{w}</li>)}
          </ul>
        </div>
      )}

      <div className="cards">
        <article>
          <p className="eyebrow">SCORE BREAKDOWN</p>
          {Object.entries(analysis.score.dimensions || {}).map(([key, dim]: [string, any]) => (
            <div key={key} className="dim-row">
              <span>{key.replace(/_/g, ' ')}</span>
              <strong>{dim.score}/{dim.max_score}</strong>
            </div>
          ))}
          {analysis.score.risks?.length > 0 && (
            <p style={{ marginTop: 8 }}><strong>Risks:</strong> {analysis.score.risks.join(' · ')}</p>
          )}
        </article>

        <article>
          <p className="eyebrow">TOP TOWN MATCH</p>
          <h3>{analysis.matches[0]?.name || 'No verified match'}</h3>
          <p>{analysis.matches[0]?.explanation || 'See market coverage notes below.'}</p>
        </article>

        <article>
          <p className="eyebrow">NEXT BEST ACTION</p>
          <h3>{analysis.brief?.next_best_action || 'Confirm the gaps'}</h3>
          <p>{analysis.brief?.questions?.[0] || ''}</p>
        </article>
      </div>

      {profileForm && (
        <div className="edit-section">
          <div className="panel-head">
            <div><p className="eyebrow">EDITABLE BUYER PROFILE</p><h3>Extracted constraints</h3></div>
            <button onClick={() => saveEdits({ recompute: true })} disabled={busy}>Save & Recompute</button>
          </div>
          <div className="form-grid">
            <label>Budget max ($)<input type="number" value={profileForm.budget_max} onChange={e => setProfileForm({ ...profileForm, budget_max: e.target.value })} /></label>
            <label>Bedrooms<input type="number" value={profileForm.bedrooms} onChange={e => setProfileForm({ ...profileForm, bedrooms: e.target.value })} /></label>
            <label>Bathrooms<input type="number" step="0.5" value={profileForm.bathrooms} onChange={e => setProfileForm({ ...profileForm, bathrooms: e.target.value })} /></label>
            <label>Property type<input value={profileForm.property_type} onChange={e => setProfileForm({ ...profileForm, property_type: e.target.value })} placeholder="single-family / condo" /></label>
            <label>Timeline<input value={profileForm.timeline} onChange={e => setProfileForm({ ...profileForm, timeline: e.target.value })} /></label>
            <label>Financing<input value={profileForm.financing_status} onChange={e => setProfileForm({ ...profileForm, financing_status: e.target.value })} /></label>
          </div>
          {evidenceEntries.length > 0 && (
            <div className="evidence-grid">
              <div className="evidence-box">
                <p className="eyebrow">SOURCE EVIDENCE QUOTES (CLICK TO HIGHLIGHT)</p>
                <ul>
                  {evidenceEntries.map(([field, ev]: [string, any]) => (
                    <li
                      key={field}
                      className={`evidence-item ${highlightedQuote === ev.quote ? 'active-quote' : ''}`}
                      onClick={() => setHighlightedQuote(highlightedQuote === ev.quote ? '' : ev.quote)}
                    >
                      <strong>{field}:</strong> "{ev.quote}"
                    </li>
                  ))}
                </ul>
              </div>
              {analysis.raw_text && (
                <div className="evidence-box">
                  <p className="eyebrow">SOURCE CONVERSATION ({analysis.source_type})</p>
                  <HighlightedSource text={analysis.raw_text} quote={highlightedQuote} />
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {analysis.evidence_warnings?.length > 0 && (
        <div className="info-state" style={{ marginTop: 14, padding: 14, borderRadius: 8 }}>
          <p className="eyebrow">MARKET COVERAGE</p>
          <ul>{analysis.evidence_warnings.map((note: string) => <li key={note}>{note}</li>)}</ul>
        </div>
      )}

      {analysis.matches?.length > 0 && (
        <div className="matches-grid">
          {analysis.matches.map((town: any) => (
            <article key={town.name} className="match-card">
              <h3>{town.name} <small>({town.region})</small></h3>
              <p>{town.explanation}</p>
              <ul>{town.facts.map((fact: string) => <li key={fact}>{fact}</li>)}</ul>
            </article>
          ))}
        </div>
      )}

      {analysis.excluded_matches?.length > 0 && (
        <details className="excluded-drawer">
          <summary>Why other towns were excluded ({analysis.excluded_matches.length})</summary>
          <ul>
            {analysis.excluded_matches.map((item: any) => (
              <li key={item.name}>
                <strong>{item.name}:</strong> {item.reason}
              </li>
            ))}
          </ul>
        </details>
      )}

      {emailForm && briefForm && (
        <div className="drafts-grid">
          <div className="email">
            <div className="panel-head">
              <div>
                <p className="eyebrow">
                  FOLLOW-UP EMAIL · {analysis.draft_source === 'openrouter' ? 'OPENROUTER AI' : 'TEMPLATE-BASED'}
                </p>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <button className="ghost" onClick={() => copyText('email', `Subject: ${emailForm.subject}\n\n${emailForm.body}`)}>
                  {copiedKey === 'email' ? 'Copied!' : 'Copy email'}
                </button>
                <button className="ghost" onClick={() => copyText('sms', emailForm.short_body || '')}>
                  {copiedKey === 'sms' ? 'Copied!' : 'Copy SMS'}
                </button>
                <a className="ghost link-btn" href={mailtoHref}>Open in Email</a>
              </div>
            </div>
            <label>Subject<input value={emailForm.subject} onChange={e => setEmailForm({ ...emailForm, subject: e.target.value })} /></label>
            <label>Email body<textarea value={emailForm.body} onChange={e => setEmailForm({ ...emailForm, body: e.target.value })} /></label>
            <label>Short SMS / text<input value={emailForm.short_body || ''} onChange={e => setEmailForm({ ...emailForm, short_body: e.target.value })} /></label>
          </div>

          <div className="email">
            <div className="panel-head">
              <div><p className="eyebrow">CALL-PREP BRIEF · EDITABLE</p></div>
              <button className="ghost" onClick={() => window.print()}>Print brief</button>
            </div>
            <label>Summary<input value={briefForm.summary} onChange={e => setBriefForm({ ...briefForm, summary: e.target.value })} /></label>
            <label>Opener<textarea value={briefForm.opener} onChange={e => setBriefForm({ ...briefForm, opener: e.target.value })} /></label>
            <label>Next best action<input value={briefForm.next_best_action} onChange={e => setBriefForm({ ...briefForm, next_best_action: e.target.value })} /></label>
          </div>
        </div>
      )}

      {emailForm && (
        <div className="action-row" style={{ marginTop: 16 }}>
          <span className="hint">Review status: <strong>{analysis.review_status}</strong> · Nothing sends automatically.</span>
          <div style={{ display: 'flex', gap: 10 }}>
            <button className="ghost" onClick={() => saveEdits()} disabled={busy}>Save drafts</button>
            <button onClick={() => saveEdits({ approve: true })} disabled={busy}>
              {analysis.review_status === 'approved' ? 'Approved ✓' : 'Approve drafts'}
            </button>
          </div>
        </div>
      )}

      {analysisEdits.length > 0 && (
        <div className="evidence-box" style={{ marginTop: 16 }}>
          <p className="eyebrow">AUDIT TRAIL ({analysisEdits.length} EDITS)</p>
          <ul>
            {analysisEdits.map((edit: any) => (
              <li key={edit.id}>
                <strong>{edit.section}</strong> updated at {new Date(edit.created_at).toLocaleString()}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  ) : null;

  const regions = Array.from(new Set(towns.map(t => t.region))).sort();
  const visibleTowns = towns.filter(t => (simRegion === 'all' ? true : t.region === simRegion));
  const simFitCount = visibleTowns.filter(t => t[simType] != null && t[simType] <= simBudget).length;
  const fmtMoney = (v: number | null | undefined) => (v == null ? '—' : `$${Math.round(v).toLocaleString()}`);

  return <main><aside>
    <div className="brand"><span className="logo">◆</span><div><strong>Agent Lead</strong><small>Copilot</small></div></div>
    <nav>
      <a className={activeTab === 'pipeline' ? 'active' : ''} onClick={() => { setActiveTab('pipeline'); startNewLead(); }} style={{ cursor: 'pointer' }}>Pipeline</a>
      <a className={activeTab === 'markets' ? 'active' : ''} onClick={() => setActiveTab('markets')} style={{ cursor: 'pointer' }}>Markets ({towns.length})</a>
    </nav>
    <div className="side-note">Drafts stay under your control.<br />Nothing sends automatically.</div>
  </aside><section>
    {activeTab === 'markets' ? (
      <>
        <header>
          <div>
            <p className="eyebrow">WORKSPACE / MARKET EXPLORER</p>
            <h1>Observed market coverage</h1>
            <p className="sub">Compare Zillow typical home values and simulate buyer budget headroom. Never a listing guarantee.</p>
          </div>
          <button className="ghost" onClick={() => setActiveTab('pipeline')}>← Back to Pipeline</button>
        </header>

        <div className="panel">
          <div className="panel-head" style={{ flexWrap: 'wrap' }}>
            <div>
              <p className="eyebrow">BUDGET SIMULATOR</p>
              <h2>Ceiling: ${simBudget.toLocaleString()} · {simFitCount} of {visibleTowns.length} cities within budget</h2>
            </div>
            <div className="pipeline-controls">
              <select className="filter" value={simType} onChange={e => setSimType(e.target.value as any)}>
                <option value="zhvi_all">All Homes ZHVI</option>
                <option value="zhvi_single_family">Single-Family ZHVI</option>
                <option value="zhvi_condo_coop">Condo / Co-op ZHVI</option>
              </select>
              <select className="filter" value={simRegion} onChange={e => setSimRegion(e.target.value)}>
                <option value="all">All regions</option>
                {regions.map(r => <option key={r} value={r}>{r}</option>)}
              </select>
            </div>
          </div>
          <input
            type="range"
            min={200000}
            max={1200000}
            step={25000}
            value={simBudget}
            onChange={e => setSimBudget(Number(e.target.value))}
            style={{ marginTop: 16 }}
          />
        </div>

        <div className="panel table">
          <div className="markets-head">
            <span>City</span><span>All Homes</span><span>Single-Family</span><span>Condo/Co-op</span><span>As Of</span><span>Simulated Fit</span>
          </div>
          {visibleTowns.map(town => {
            const val = town[simType] as number | null;
            const fits = val != null && val <= simBudget;
            return (
              <div className="markets-row" key={town.town_id}>
                <div><strong>{town.name}</strong><br /><small className="hint">FIPS {town.census_place_fips}</small></div>
                <span>{fmtMoney(town.zhvi_all)}</span>
                <span>{fmtMoney(town.zhvi_single_family)}</span>
                <span>{fmtMoney(town.zhvi_condo_coop)}</span>
                <span>{town.zillow_as_of || '—'}</span>
                <span className={`tier ${val == null ? '' : fits ? 'Hot' : ''}`} style={fits ? { background: '#eaf6e3', color: '#2b5424' } : undefined}>
                  {val == null ? 'Missing series' : fits ? `Fits (+$${Math.round(simBudget - val).toLocaleString()})` : 'Over ceiling'}
                </span>
              </div>
            );
          })}
        </div>
      </>
    ) : (
      <>
    <header>
      <div>
        <p className="eyebrow">WORKSPACE / PIPELINE</p>
        <h1>{selectedLead ? `Lead: ${selectedLead.name}` : 'Lead command center'}</h1>
        <p className="sub">Turn buyer conversations into your next best action.</p>
      </div>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        {selectedLead && (
          <>
            <select
              className="filter"
              value={selectedLead.stage}
              onChange={e => updateStage(selectedLead.id, e.target.value)}
            >
              {STAGES.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
            {selectedLead.stage !== 'contacted' && (
              <button className="ghost" onClick={() => updateStage(selectedLead.id, 'contacted')}>Mark contacted</button>
            )}
            <button className="ghost" onClick={() => exportCrm(selectedLead.id)}>Export to CRM</button>
            <button className="ghost" onClick={startNewLead}>+ New lead</button>
            <button className="danger-btn" onClick={() => removeLead(selectedLead.id)}>Delete</button>
          </>
        )}
        {!selectedLead && <button className="ghost">● Local workspace</button>}
      </div>
    </header>

    {requestError && <div className="request-error">{requestError}</div>}
    {statusMessage && <div className="status-banner">{statusMessage}</div>}

    {selectedLead && leadAnalyses.length > 1 && (
      <div className="version-bar">
        <span className="eyebrow" style={{ margin: 0 }}>SAVED ANALYSES:</span>
        {leadAnalyses.map((item: any, idx: number) => (
          <button
            key={item.id}
            className={item.id === analysis?.id ? 'version-pill active-pill' : 'version-pill'}
            onClick={() => { setAnalysis(item); syncForms(item); }}
          >
            #{item.id} ({item.status}){idx === 0 ? ' · Latest' : ''}
          </button>
        ))}
      </div>
    )}

    <div className="grid"><div className="panel intake">
      <div className="panel-head">
        <div>
          <p className="eyebrow">{selectedLead ? `RE-ANALYZE LEAD #${selectedLead.id}` : 'NEW ANALYSIS'}</p>
          <h2>{selectedLead ? `Add conversation for ${selectedLead.name}` : 'Capture a buyer conversation'}</h2>
        </div>
        <select className="filter" value={sourceType} onChange={e => setSourceType(e.target.value)}>
          <option value="chat">Chat</option>
          <option value="call_notes">Call notes</option>
          <option value="email">Email</option>
          <option value="intake_form">Intake form</option>
        </select>
      </div>
      <div className="preset-bar">
        <span className="hint">Try sample:</span>
        {SAMPLE_PRESETS.map(preset => (
          <button key={preset.id} type="button" className="preset-pill" onClick={() => applyPreset(preset)}>
            {preset.label}
          </button>
        ))}
      </div>
      {!selectedLead && (
        <input placeholder="Buyer name (optional)" value={name} onChange={event => setName(event.target.value)} />
      )}
      <textarea
        className={dragActive ? 'drag-active' : ''}
        placeholder="Paste chat, call notes, or an email thread — or drop a .txt/.eml file here (Ctrl+Enter to analyze)..."
        value={text}
        onChange={event => setText(event.target.value)}
        onKeyDown={event => {
          if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
            event.preventDefault();
            runAnalysis();
          }
        }}
        onDragOver={event => { event.preventDefault(); setDragActive(true); }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleFileDrop}
      />
      <div className="action-row">
        <span className="hint">Evidence-grounded · null by default · Ctrl+Enter to run</span>
        <button onClick={runAnalysis} disabled={busy}>
          {busy ? 'Analyzing…' : selectedLead ? 'Re-analyze lead' : 'Analyze lead'}
        </button>
      </div>
    </div><div className="panel snapshot">
      <p className="eyebrow">PIPELINE SNAPSHOT</p><div className="stat-row"><div><b>{leads.length}</b><span>Active leads</span></div><div><b>{leads.filter(item => item.tier === 'Hot').length}</b><span>Hot leads</span></div></div>
      <div className="mini-list">
        {leads.slice(0, 4).map(lead => (
          <div className="mini clickable" key={lead.id} onClick={() => selectLead(lead)}>
            <span className={'dot ' + (lead.tier || '')}></span>
            <span>{lead.name}</span>
            <strong>{lead.score ?? '—'}</strong>
          </div>
        ))}
      </div>
    </div></div>

    {busy && progressSteps.length > 0 && (
      <div className="panel result progress-panel">
        <p className="eyebrow">LIVE WORKFLOW PROGRESS</p>
        <div className="progress-steps">
          {progressSteps.map(step => (
            <span key={step.node} className={`progress-chip status-${step.status}`}>
              {step.node.replace(/_/g, ' ')} · {step.status}
            </span>
          ))}
        </div>
      </div>
    )}

    {resultPanel}

    <div className="panel table">
      <div className="panel-head">
        <div><p className="eyebrow">ACTIVE PIPELINE</p><h2>Recent leads</h2></div>
        <div className="pipeline-controls">
          <input
            className="search-input"
            placeholder="Search buyer, town, tier..."
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
          />
          <select className="filter" value={sortBy} onChange={e => setSortBy(e.target.value as any)}>
            <option value="newest">Newest</option>
            <option value="score_desc">Highest score</option>
            <option value="score_asc">Lowest score</option>
            <option value="name_asc">Name A–Z</option>
          </select>
          <select className="filter" value={stageFilter} onChange={e => setStageFilter(e.target.value)}>
            <option value="all">All stages</option>
            {STAGES.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
      </div>
      <div className="table-head"><span>Buyer</span><span>Signal</span><span>Stage</span><span>Top town</span><span>Score</span></div>
      {filteredLeads.map(lead => (
        <div
          className={`table-row clickable ${selectedLead?.id === lead.id ? 'selected-row' : ''}`}
          key={lead.id}
          onClick={() => selectLead(lead)}
        >
          <strong>{lead.name}</strong>
          <span className={'tier ' + (lead.tier || '')}>{lead.tier || 'New'}</span>
          <span>{lead.stage}</span>
          <span>{lead.top_town || '—'}</span>
          <b>{lead.score ?? '—'}</b>
        </div>
      ))}
      {filteredLeads.length === 0 && <p className="sub" style={{ paddingTop: 12 }}>No leads match your current filter.</p>}
    </div>
      </>
    )}
  </section></main>;
}

createRoot(document.getElementById('root')!).render(<App />);
