/** API client behaviour, including how backend errors surface. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiRequestError, api } from '@/lib/api';

function mockFetch(status: number, body: unknown, contentType = 'application/json') {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    statusText: 'mocked',
    headers: { get: () => contentType },
    json: async () => body,
    text: async () => (typeof body === 'string' ? body : JSON.stringify(body)),
  });
  globalThis.fetch = fetchMock as never;
  return fetchMock;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('api client', () => {
  it('calls the versioned API under a relative path, so no host is baked in', async () => {
    const fetchMock = mockFetch(200, { status: 'ok' });
    await api.health();
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/health', expect.anything());
  });

  it('preserves the backend error code so the UI can distinguish failures', async () => {
    mockFetch(404, { code: 'analysis_not_found', message: "No analysis with id 'x'." });
    await expect(api.analysisStatus('x')).rejects.toBeInstanceOf(ApiRequestError);
    try {
      await api.analysisStatus('x');
    } catch (error) {
      const err = error as ApiRequestError;
      expect(err.code).toBe('analysis_not_found');
      expect(err.status).toBe(404);
      expect(err.message).toContain('No analysis');
    }
  });

  it('reports a validation failure without discarding its message', async () => {
    mockFetch(422, {
      code: 'validation_error',
      message: 'The two ingredients are identical.',
    });
    try {
      await api.startAnalysis({ ingredient_a: 'warfarin', ingredient_b: 'warfarin' });
      expect.unreachable('should have thrown');
    } catch (error) {
      expect((error as ApiRequestError).code).toBe('validation_error');
      expect((error as ApiRequestError).message).toContain('identical');
    }
  });

  it('sends the pair-resolution payload in the shape the backend expects', async () => {
    const fetchMock = mockFetch(200, { a: {}, b: {}, distinct: true, conflict: null });
    await api.resolvePair('warfarin', 'ibuprofen');
    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse((init as RequestInit).body as string)).toEqual({
      a: { query: 'warfarin' },
      b: { query: 'ibuprofen' },
    });
  });

  it('returns the report as text rather than attempting to parse markdown as JSON', async () => {
    mockFetch(200, '# Drug Combination Research Assessment', 'text/markdown');
    const markdown = await api.analysisReportMarkdown('an_1');
    expect(markdown).toContain('# Drug Combination Research Assessment');
  });

  it('builds export URLs for both report formats', () => {
    expect(api.reportUrl('an_1', 'markdown')).toBe('/api/v1/analysis/an_1/report');
    expect(api.reportUrl('an_1', 'pdf')).toContain('format=pdf');
  });

  it('encodes a suggestion query so a name with spaces is safe', async () => {
    const fetchMock = mockFetch(200, []);
    await api.suggest('acetylsalicylic acid');
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/drugs/suggest?q=acetylsalicylic%20acid');
  });
});
