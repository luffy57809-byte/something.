import { looksLikeToken, shareUrl, shareErrorText, sharedTitle } from './shareHelpers';

describe('share links', () => {
  test('the address a friend opens', () => {
    expect(shareUrl('https://site.com', 'abcDEF123456_-xyz')).toBe('https://site.com/shared/abcDEF123456_-xyz');
    expect(shareUrl('https://site.com/', 'abcDEF123456_-xyz')).toBe('https://site.com/shared/abcDEF123456_-xyz');
  });

  test('only well-formed tokens are accepted', () => {
    expect(looksLikeToken('abcDEF123456_-xyz')).toBe(true);
    expect(looksLikeToken('short')).toBe(false);
    expect(looksLikeToken('has spaces in it 123456')).toBe(false);
    expect(looksLikeToken('../../etc/passwd/........')).toBe(false);
    expect(looksLikeToken(null)).toBe(false);
    expect(looksLikeToken(12345678901234567)).toBe(false);
  });

  test('error text uses the servers message when there is one', () => {
    expect(shareErrorText({ response: { data: { detail: 'Limit reached' } } }, 'fallback')).toBe('Limit reached');
    expect(shareErrorText({ response: { data: { detail: [{ msg: 'x' }] } } }, 'fallback')).toBe('fallback');
    expect(shareErrorText({ response: { data: { detail: '' } } }, 'fallback')).toBe('fallback');
    expect(shareErrorText(new Error('network'), 'fallback')).toBe('fallback');
    expect(shareErrorText(undefined, 'fallback')).toBe('fallback');
  });

  test('tab title', () => {
    expect(sharedTitle({ white: 'alice', black: 'bob' })).toBe('alice vs bob | Chesslytic');
    expect(sharedTitle(null)).toBe('Shared game | Chesslytic');
    expect(sharedTitle({ white: 'alice' })).toBe('Shared game | Chesslytic');
  });
});
