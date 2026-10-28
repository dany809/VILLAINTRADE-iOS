import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, test } from 'vitest';

// iOS WebKit automatically zooms focused text fields when computed font-size < 16px.
// A higher-specificity login selector previously overrode the mobile 16px rule.
const css = readFileSync(resolve(process.cwd(), 'src/style.css'), 'utf8');
const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8');

describe('iPhone login viewport', () => {
  test('the specific login input rule never reduces text below 16px', () => {
    const match = css.match(/\.login-panel input\{font-size:(\d+)px\}/);
    expect(match).not.toBeNull();
    expect(Number(match![1])).toBeGreaterThanOrEqual(16);
  });
  test('mobile override covers all select controls and the login selector', () => {
    expect(css).toMatch(/@media\(max-width:599px\)\{input,select,textarea\{font-size:16px\}\.login-panel input,\.market-form select,\.chart-tools select\{font-size:16px\}\}/);
  });
  test('native Safari viewport allows layout to follow device width and safe areas', () => {
    expect(html).toContain('width=device-width,initial-scale=1,viewport-fit=cover');
    expect(html).not.toMatch(/user-scalable\s*=\s*no|maximum-scale\s*=\s*1/i);
  });
});
