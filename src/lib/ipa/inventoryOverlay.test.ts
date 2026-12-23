import { expect, it } from 'vitest';
import type { Inventory } from '../../schemas';
import { buildInventoryOverlay, segmentForBase } from './inventoryOverlay';
import { normalize } from './normalize';

const inventory = (...segments: string[]) =>
  ({
    phonemes: segments.map((segment) => ({ segment, segmentClass: 'consonant' })),
  }) as unknown as Inventory;

it('normalize strips marks and length, and keeps ç apart from c', () => {
  expect(normalize('t̪')).toBe('t');
  expect(normalize('eː')).toBe('e');
  expect(normalize('ç')).toBe('ç');
  expect(normalize('çː')).toBe('ç');
  expect(normalize('ç̟ʷ'.normalize('NFD'))).toBe('ç');
  expect(normalize('c̟')).toBe('c');
  expect(normalize('c\u0334\u0327')).toBe('ç'); // another mark between c and its cedilla
});

it('a long ç lights the ç tile, not the c tile', () => {
  const overlay = buildInventoryOverlay(inventory('çː'));
  expect([...overlay.activeBases]).toEqual(['ç']);
  expect(segmentForBase(overlay, 'ç')).toBe('çː');
  expect(segmentForBase(overlay, 'c')).toBe('c');
});
