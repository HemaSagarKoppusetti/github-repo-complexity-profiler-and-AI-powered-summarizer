import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AiReportTab } from '../components/Tabs/AiReportTab';
import { api } from '../api/client';
import { StructuredReport } from '../types/analysis';

vi.mock('../api/client', () => ({
  api: {
    rerunReport: vi.fn(),
    getReportMdUrl: (id: string) => `/api/analyses/${id}/report.md`,
    getReportPdfUrl: (id: string) => `/api/analyses/${id}/report.pdf`,
    getReportHtmlUrl: (id: string) => `/api/analyses/${id}/report.html`,
    getReportDocxUrl: (id: string) => `/api/analyses/${id}/report.docx`,
    getExportJsonUrl: (id: string) => `/api/analyses/${id}/export.json`,
  },
}));

const report: StructuredReport = {
  headline: 'Static evidence points to a focused review.',
  health: { rating: 'Watch', score: null, rationale: 'Runtime data is unavailable.' },
  purpose: {
    summary: 'The project profiles GitHub repositories.',
    problem_solved: 'It summarizes code complexity.',
    primary_functionality: ['Scan repository files'],
  },
  architecture: {
    summary: 'A scanner feeds report generation.',
    components: [{
      name: 'Scanner',
      responsibility: 'Collects source metrics.',
      files: ['backend/app/core/scanner.py'],
      complexity: 'Low',
    }],
    dependencies: ['radon'],
    design_observations: ['Analysis stages are separated.'],
  },
  strengths: [{ title: 'Clear stages', description: 'Stages have focused responsibilities.', evidence: ['scanner stage'] }],
  concerns: [{
    severity: 'High',
    title: 'Focused concern',
    description: 'Measured evidence warrants review.',
    evidence: ['backend/app/core/scanner.py'],
    recommendation: 'Add a targeted regression test.',
  }],
  key_insights: [{
    title: 'Insight',
    description: 'This is a technical observation.',
    impact: 'Medium',
    evidence: ['3 commits'],
  }],
  roadmap: {
    '30_days': ['Review the scanner'],
    '60_days': [],
    '90_days': [],
  },
  limitations: ['No runtime telemetry was available.'],
};

describe('AiReportTab', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders structured report fields and never prints serialized JSON', () => {
    const { container } = render(
      <AiReportTab
        analysisId="analysis-1"
        repoName="example"
        report={report}
        reportStatus="completed"
      />,
    );

    expect(screen.getByText(report.headline)).toBeInTheDocument();
    expect(screen.getByText('Project purpose')).toBeInTheDocument();
    expect(screen.getByText('Scanner')).toBeInTheDocument();
    expect(screen.getByText('High')).toBeInTheDocument();
    expect(container.textContent).not.toContain(JSON.stringify(report));
    expect(container.textContent).not.toContain('{"headline"');
  });

  it('renders empty report sections without showing undefined values', () => {
    const emptyReport: StructuredReport = {
      ...report,
      strengths: [],
      concerns: [],
      key_insights: [],
      architecture: { ...report.architecture, components: [], dependencies: [], design_observations: [] },
      roadmap: { '30_days': [], '60_days': [], '90_days': [] },
      limitations: [],
    };
    const { container } = render(
      <AiReportTab analysisId="analysis-1" repoName="example" report={emptyReport} reportStatus="completed" />,
    );

    expect(screen.getByText('No concerns were established from available evidence.')).toBeInTheDocument();
    expect(container.textContent).not.toContain('undefined');
    expect(container.textContent).not.toContain('null');
  });

  it('normalizes missing optional fields from older saved reports', () => {
    const { container } = render(
      <AiReportTab
        analysisId="analysis-1"
        repoName="example"
        report={{ headline: 'Legacy report' }}
        reportStatus="completed"
      />,
    );

    expect(screen.getByText('Legacy report')).toBeInTheDocument();
    expect(screen.getByText('No concerns were established from available evidence.')).toBeInTheDocument();
    expect(container.textContent).not.toContain('undefined');
    expect(container.textContent).not.toContain('null');
  });

  it('uses the validated structured response when regenerating', async () => {
    const updated = { ...report, headline: 'Updated structured report.' };
    vi.mocked(api.rerunReport).mockResolvedValue({
      id: 'analysis-1',
      report_status: 'completed',
      report_text: '# ignored visible content',
      report_json: updated,
      diagnostics: [],
    });
    const onReportUpdated = vi.fn();
    render(
      <AiReportTab
        analysisId="analysis-1"
        repoName="example"
        report={report}
        reportStatus="completed"
        onReportUpdated={onReportUpdated}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /regenerate report/i }));

    await waitFor(() => expect(screen.getByText(updated.headline)).toBeInTheDocument());
    expect(onReportUpdated).toHaveBeenCalledWith(updated);
    expect(screen.queryByText('# ignored visible content')).not.toBeInTheDocument();
  });

  it('keeps the report readable and shows an error when regeneration fails', async () => {
    vi.mocked(api.rerunReport).mockRejectedValue(new Error('Service unavailable'));
    render(
      <AiReportTab
        analysisId="analysis-1"
        repoName="example"
        report={report}
        reportStatus="completed"
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /regenerate report/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Service unavailable');
    expect(screen.getByText(report.headline)).toBeInTheDocument();
  });
});
