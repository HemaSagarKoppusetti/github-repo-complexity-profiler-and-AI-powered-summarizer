import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  FileCode,
  FileSpreadsheet,
  FileText,
  FileType,
  Globe,
  RefreshCw,
} from 'lucide-react';
import { api } from '../../api/client';
import { DataQualityDiagnostic, ReportSeverity, StructuredReport } from '../../types/analysis';

interface AiReportTabProps {
  analysisId: string;
  repoName: string;
  report: unknown;
  diagnostics?: DataQualityDiagnostic[];
  reportStatus: string;
  onReportUpdated?: (report: StructuredReport) => void;
}

const severityStyles: Record<ReportSeverity, string> = {
  Critical: 'border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300',
  High: 'border-orange-300 bg-orange-50 text-orange-800 dark:border-orange-900 dark:bg-orange-950/40 dark:text-orange-300',
  Medium: 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300',
  Low: 'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300',
};

const healthStyles = {
  Healthy: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300',
  Watch: 'bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300',
  Critical: 'bg-rose-100 text-rose-800 dark:bg-rose-950/50 dark:text-rose-300',
} as const;

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function stringValue(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function normalizeReport(value: unknown): StructuredReport | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
  const input = asRecord(value);
  const health = asRecord(input.health);
  const purpose = asRecord(input.purpose);
  const architecture = asRecord(input.architecture);
  const roadmap = asRecord(input.roadmap);
  const rating = health.rating === 'Healthy' || health.rating === 'Critical' ? health.rating : 'Watch';
  const score = typeof health.score === 'number' && Number.isFinite(health.score)
    && health.score >= 0 && health.score <= 100 ? health.score : null;
  const impact = (item: unknown): 'Low' | 'Medium' | 'High' =>
    item === 'Low' || item === 'High' ? item : 'Medium';

  return {
    headline: stringValue(input.headline, 'Repository assessment'),
    health: {
      rating,
      score,
      rationale: stringValue(health.rationale, 'Health rationale is unavailable.'),
    },
    purpose: {
      summary: stringValue(purpose.summary, 'Repository purpose is unavailable.'),
      problem_solved: stringValue(purpose.problem_solved),
      primary_functionality: stringList(purpose.primary_functionality),
    },
    architecture: {
      summary: stringValue(architecture.summary, 'Architecture details are unavailable.'),
      components: (Array.isArray(architecture.components) ? architecture.components : []).map((item) => {
        const component = asRecord(item);
        const complexity = component.complexity === 'Medium' || component.complexity === 'High'
          ? component.complexity : 'Low';
        return {
          name: stringValue(component.name, 'Unnamed component'),
          responsibility: stringValue(component.responsibility, 'Responsibility unavailable.'),
          files: stringList(component.files),
          complexity,
        };
      }),
      dependencies: stringList(architecture.dependencies),
      design_observations: stringList(architecture.design_observations),
    },
    strengths: (Array.isArray(input.strengths) ? input.strengths : []).map((item) => {
      const strength = asRecord(item);
      return {
        title: stringValue(strength.title, 'Strength'),
        description: stringValue(strength.description),
        evidence: stringList(strength.evidence),
      };
    }),
    concerns: (Array.isArray(input.concerns) ? input.concerns : []).map((item) => {
      const concern = asRecord(item);
      const severity = concern.severity === 'Low' || concern.severity === 'High' || concern.severity === 'Critical'
        ? concern.severity : 'Medium';
      return {
        severity,
        title: stringValue(concern.title, 'Concern'),
        description: stringValue(concern.description),
        evidence: stringList(concern.evidence),
        recommendation: stringValue(concern.recommendation),
      };
    }),
    key_insights: (Array.isArray(input.key_insights) ? input.key_insights : []).map((item) => {
      const insight = asRecord(item);
      return {
        title: stringValue(insight.title, 'Technical insight'),
        description: stringValue(insight.description),
        impact: impact(insight.impact),
        evidence: stringList(insight.evidence),
      };
    }),
    roadmap: {
      '30_days': stringList(roadmap['30_days'] ?? roadmap.days_30),
      '60_days': stringList(roadmap['60_days'] ?? roadmap.days_60),
      '90_days': stringList(roadmap['90_days'] ?? roadmap.days_90),
    },
    limitations: stringList(input.limitations),
  };
}

function reportAsMarkdown(report: StructuredReport): string {
  const lines = [
    `# ${report.headline}`,
    '',
    '## Executive summary',
    `Health: ${report.health.rating}`,
    `Health score: ${report.health.score == null ? 'Not scored' : `${report.health.score}/100`}`,
    report.health.rationale,
    '',
    '## Project purpose',
    report.purpose.summary,
    `Problem solved: ${report.purpose.problem_solved || 'Not established by available evidence.'}`,
    ...report.purpose.primary_functionality.map((item) => `- ${item}`),
    '',
    '## Architecture',
    report.architecture.summary,
    ...report.architecture.components.map(
      (item) => `- ${item.name} (${item.complexity}): ${item.responsibility}${item.files.length ? ` — ${item.files.join(', ')}` : ''}`
    ),
    `Dependencies: ${report.architecture.dependencies.join(', ') || 'None verified'}`,
    ...report.architecture.design_observations.map((item) => `- ${item}`),
    '',
    '## Strengths',
    ...report.strengths.map((item) => `- **${item.title}:** ${item.description}${item.evidence.length ? ` Evidence: ${item.evidence.join('; ')}` : ''}`),
    '',
    '## Risk assessment',
    ...report.concerns.map((item) =>
      `- **${item.severity} — ${item.title}:** ${item.description}${item.evidence.length ? ` Evidence: ${item.evidence.join('; ')}` : ''}${item.recommendation ? ` Action: ${item.recommendation}` : ''}`
    ),
    '',
    '## Key technical insights',
    ...report.key_insights.map((item) =>
      `- **${item.title} (${item.impact} impact):** ${item.description}${item.evidence.length ? ` Evidence: ${item.evidence.join('; ')}` : ''}`
    ),
    '',
    '## Improvement roadmap',
    '### Next 30 days',
    ...report.roadmap['30_days'].map((item) => `- ${item}`),
    '### Next 60 days',
    ...report.roadmap['60_days'].map((item) => `- ${item}`),
    '### Next 90 days',
    ...report.roadmap['90_days'].map((item) => `- ${item}`),
    '',
    '## Limitations and data quality',
    ...report.limitations.map((item) => `- ${item}`),
  ];
  return lines.join('\n');
}

const EmptyList = ({ children }: { children: React.ReactNode }) => (
  <p className="text-sm text-slate-500 dark:text-slate-400">{children}</p>
);

export const AiReportTab: React.FC<AiReportTabProps> = ({
  analysisId,
  repoName,
  report,
  diagnostics = [],
  reportStatus,
  onReportUpdated,
}) => {
  const [currentReport, setCurrentReport] = useState<StructuredReport | null>(() => normalizeReport(report));
  const [currentReportStatus, setCurrentReportStatus] = useState(reportStatus);
  const [copied, setCopied] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [regenError, setRegenError] = useState<string | null>(null);
  const [copyError, setCopyError] = useState<string | null>(null);

  useEffect(() => setCurrentReport(normalizeReport(report)), [report]);
  useEffect(() => setCurrentReportStatus(reportStatus), [reportStatus]);

  const handleCopy = async () => {
    if (!currentReport) return;
    try {
      await navigator.clipboard.writeText(reportAsMarkdown(currentReport));
      setCopied(true);
      setCopyError(null);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopyError('Clipboard access is unavailable. You can still download the Markdown report.');
    }
  };

  const handleRegenerate = async () => {
    setRegenerating(true);
    setRegenError(null);
    try {
      const response = await api.rerunReport(analysisId);
      const updatedReport = normalizeReport(response.report_json);
      if (!updatedReport) throw new Error('The server returned no valid structured report.');
      setCurrentReport(updatedReport);
      setCurrentReportStatus(response.report_status);
      onReportUpdated?.(updatedReport);
      if (response.report_status === 'failed') {
        setRegenError('AI generation was unavailable. The displayed report is the evidence-based fallback.');
      }
    } catch (err: unknown) {
      setRegenError(err instanceof Error ? err.message : 'Failed to regenerate report.');
    } finally {
      setRegenerating(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h3 className="text-base font-bold text-slate-900 dark:text-white">
            Architectural &amp; Risk Assessment
          </h3>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            A structured assessment grounded in repository metrics and available Git history.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {currentReport && (
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? 'Copied' : 'Copy formatted report'}
            </button>
          )}
          <button
            type="button"
            onClick={handleRegenerate}
            disabled={regenerating}
            className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-blue-700 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${regenerating ? 'animate-spin' : ''}`} />
            {regenerating ? 'Regenerating...' : 'Regenerate report'}
          </button>
        </div>
      </div>

      {currentReportStatus === 'failed' && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 dark:border-amber-900 dark:bg-amber-950/40">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" />
          <p className="text-sm text-amber-800 dark:text-amber-300">
            AI generation was unavailable. Any report shown below is a structured, evidence-based fallback; repository metrics remain available.
          </p>
        </div>
      )}
      {(regenError || copyError) && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
          {regenError || copyError}
        </div>
      )}

      {!currentReport ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-8 text-center dark:border-slate-800 dark:bg-slate-900">
          <h4 className="font-semibold text-slate-900 dark:text-white">
            {currentReportStatus === 'pending' ? 'Report is not ready yet' : 'Structured report unavailable'}
          </h4>
          <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
            No validated report data is available to display. Regenerate the report to try again.
          </p>
        </section>
      ) : (
        <>
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <div className="flex flex-col gap-5 md:flex-row md:items-start md:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{repoName} · Executive summary</p>
                <h2 className="mt-2 text-xl font-bold leading-snug text-slate-900 dark:text-white">{currentReport.headline}</h2>
                <p className="mt-3 max-w-4xl text-sm leading-6 text-slate-600 dark:text-slate-300">{currentReport.health.rationale}</p>
              </div>
              <div className="flex shrink-0 flex-col items-start gap-2 md:items-end">
                <span className={`rounded-full px-3 py-1 text-xs font-bold ${healthStyles[currentReport.health.rating]}`}>
                  {currentReport.health.rating}
                </span>
                <span className="text-sm font-semibold text-slate-700 dark:text-slate-300">
                  Health score: {currentReport.health.score == null ? 'Not scored' : `${currentReport.health.score}/100`}
                </span>
              </div>
            </div>
            <div className="mt-5 grid gap-4 border-t border-slate-100 pt-5 dark:border-slate-800 md:grid-cols-2">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">Project overview</h3>
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{currentReport.purpose.summary}</p>
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">Problem addressed</h3>
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
                  {currentReport.purpose.problem_solved || 'Not established by available evidence.'}
                </p>
              </div>
            </div>
          </section>

          <section className="grid gap-4 lg:grid-cols-2">
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h3 className="text-base font-bold text-slate-900 dark:text-white">Project purpose</h3>
              {currentReport.purpose.primary_functionality.length ? (
                <ul className="mt-3 list-inside list-disc space-y-2 text-sm text-slate-600 dark:text-slate-300">
                  {currentReport.purpose.primary_functionality.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}
                </ul>
              ) : <EmptyList>No primary functionality was verified.</EmptyList>}
            </article>
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h3 className="text-base font-bold text-slate-900 dark:text-white">Architecture overview</h3>
              <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-300">{currentReport.architecture.summary}</p>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {currentReport.architecture.components.map((component, index) => (
                  <div key={`${component.name}-${index}`} className="rounded-xl border border-slate-200 p-4 dark:border-slate-700">
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="font-semibold text-slate-900 dark:text-white">{component.name}</h4>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">{component.complexity}</span>
                    </div>
                    <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{component.responsibility}</p>
                    {component.files.length > 0 && <p className="mt-2 break-words font-mono text-xs text-blue-600 dark:text-blue-400">{component.files.join(', ')}</p>}
                  </div>
                ))}
              </div>
              {currentReport.architecture.components.length === 0 && <EmptyList>No architecture components were verified.</EmptyList>}
              <div className="mt-4 space-y-3">
                <div><h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">Dependencies</h4>
                  {currentReport.architecture.dependencies.length ? <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{currentReport.architecture.dependencies.join(', ')}</p> : <EmptyList>No dependencies were reported in the structured assessment.</EmptyList>}
                </div>
                <div><h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">Design observations</h4>
                  {currentReport.architecture.design_observations.length ? <ul className="mt-1 list-inside list-disc space-y-1 text-sm text-slate-600 dark:text-slate-300">{currentReport.architecture.design_observations.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul> : <EmptyList>No design observations were returned.</EmptyList>}
                </div>
              </div>
            </article>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Strengths</h3>
            {currentReport.strengths.length ? (
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {currentReport.strengths.map((item, index) => (
                  <article key={`${item.title}-${index}`} className="rounded-xl border border-emerald-100 bg-emerald-50/60 p-4 dark:border-emerald-950 dark:bg-emerald-950/20">
                    <h4 className="font-semibold text-slate-900 dark:text-white">{item.title}</h4>
                    <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{item.description}</p>
                    {item.evidence.length > 0 && <details className="mt-3 text-xs text-slate-500 dark:text-slate-400"><summary className="cursor-pointer font-semibold">Supporting evidence</summary><ul className="mt-2 list-inside list-disc space-y-1">{item.evidence.map((entry, i) => <li key={`${entry}-${i}`}>{entry}</li>)}</ul></details>}
                  </article>
                ))}
              </div>
            ) : <EmptyList>No strengths were established from available evidence.</EmptyList>}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Risk assessment</h3>
            {currentReport.concerns.length ? (
              <div className="mt-4 space-y-3">
                {currentReport.concerns.map((item, index) => (
                  <article key={`${item.title}-${index}`} className={`rounded-xl border p-4 ${severityStyles[item.severity]}`}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-full bg-white/70 px-2 py-0.5 text-[11px] font-bold dark:bg-slate-950/30">{item.severity}</span>
                      <h4 className="font-semibold">{item.title}</h4>
                    </div>
                    <p className="mt-2 text-sm">{item.description}</p>
                    {item.evidence.length > 0 && <details className="mt-3 text-xs"><summary className="cursor-pointer font-semibold">Supporting evidence</summary><ul className="mt-2 list-inside list-disc space-y-1">{item.evidence.map((entry, i) => <li key={`${entry}-${i}`}>{entry}</li>)}</ul></details>}
                    {item.recommendation && <p className="mt-3 text-sm"><strong>Recommended action:</strong> {item.recommendation}</p>}
                  </article>
                ))}
              </div>
            ) : <EmptyList>No concerns were established from available evidence.</EmptyList>}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Key technical insights</h3>
            {currentReport.key_insights.length ? (
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {currentReport.key_insights.map((item, index) => (
                  <article key={`${item.title}-${index}`} className="rounded-xl border border-slate-200 p-4 dark:border-slate-700">
                    <div className="flex items-start justify-between gap-3"><h4 className="font-semibold text-slate-900 dark:text-white">{item.title}</h4><span className="shrink-0 rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700 dark:bg-blue-950/50 dark:text-blue-300">{item.impact} impact</span></div>
                    <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{item.description}</p>
                    {item.evidence.length > 0 && <details className="mt-3 text-xs text-slate-500 dark:text-slate-400"><summary className="cursor-pointer font-semibold">Evidence</summary><ul className="mt-2 list-inside list-disc space-y-1">{item.evidence.map((entry, i) => <li key={`${entry}-${i}`}>{entry}</li>)}</ul></details>}
                  </article>
                ))}
              </div>
            ) : <EmptyList>No technical insights were returned.</EmptyList>}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Improvement roadmap</h3>
            <div className="mt-4 grid gap-4 md:grid-cols-3">
              {([
                ['Next 30 Days', currentReport.roadmap['30_days']],
                ['Next 60 Days', currentReport.roadmap['60_days']],
                ['Next 90 Days', currentReport.roadmap['90_days']],
              ] as const).map(([title, actions]) => (
                <article key={title} className="rounded-xl border border-slate-200 p-4 dark:border-slate-700">
                  <h4 className="font-semibold text-blue-700 dark:text-blue-300">{title}</h4>
                  {actions.length ? <ul className="mt-3 list-inside list-disc space-y-2 text-sm text-slate-600 dark:text-slate-300">{actions.map((action, index) => <li key={`${action}-${index}`}>{action}</li>)}</ul> : <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">No evidence-specific action was established.</p>}
                </article>
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-slate-50 p-5 dark:border-slate-800 dark:bg-slate-950/50">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Limitations and data quality</h3>
            {diagnostics.length > 0 && (
              <ul className="mt-3 space-y-2 text-sm text-slate-600 dark:text-slate-300">
                {diagnostics.map((item, index) => (
                  <li key={`${item.stage}-${item.file ?? ''}-${index}`}>
                    <strong>{item.severity} · {item.stage}</strong>
                    {item.file ? ` · ${item.file}` : ''}: {item.message}
                  </li>
                ))}
              </ul>
            )}
            {currentReport.limitations.length ? <ul className="mt-3 list-inside list-disc space-y-2 text-sm text-slate-600 dark:text-slate-300">{currentReport.limitations.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul> : diagnostics.length === 0 ? <EmptyList>No additional limitations were recorded.</EmptyList> : null}
          </section>
        </>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <h4 className="mb-3 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-500">
          <Download className="h-4 w-4 text-blue-500" />
          Export artifacts
        </h4>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <a href={api.getReportMdUrl(analysisId)} download={`${repoName}_report.md`} className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 p-3 text-xs font-medium text-slate-800 hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-800"><FileText className="h-4 w-4 text-blue-500" />Download Markdown</a>
          <a href={api.getReportPdfUrl(analysisId)} download={`${repoName}_report.pdf`} className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 p-3 text-xs font-medium text-slate-800 hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-800"><FileSpreadsheet className="h-4 w-4 text-rose-500" />Download PDF</a>
          <a href={api.getReportHtmlUrl(analysisId)} download={`${repoName}_report.html`} className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 p-3 text-xs font-medium text-slate-800 hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-800"><Globe className="h-4 w-4 text-orange-500" />Download HTML</a>
          <a href={api.getReportDocxUrl(analysisId)} download={`${repoName}_report.docx`} className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 p-3 text-xs font-medium text-slate-800 hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-800"><FileType className="h-4 w-4 text-blue-700" />Download DOCX</a>
          <a href={api.getExportJsonUrl(analysisId)} download={`${repoName}_export.json`} className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 p-3 text-xs font-medium text-slate-800 hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-800"><FileCode className="h-4 w-4 text-emerald-500" />Export JSON</a>
        </div>
      </section>
    </div>
  );
};
