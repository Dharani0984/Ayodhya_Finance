/** Read the server's rule-registry result without inventing client-side rules. */
export function applicationReadinessState(result, error = '') {
  const items = Array.isArray(result?.items) ? result.items : [];
  const failed = Boolean(error || result?.error || !result || items.length === 0);
  return {
    items,
    error: error || result?.error || (!result ? 'Readiness has not been checked' : items.length === 0 ? 'No readiness rules are configured' : ''),
    canSubmit: !failed && result?.ready === true && items.every(item => item.done === true),
    completed: items.filter(item => item.done === true).length,
    required: items.length,
  };
}
