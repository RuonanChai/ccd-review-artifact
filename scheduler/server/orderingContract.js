/**
 * v2 (P0-8): bonsai uses the outdoor ordering contract verbatim.
 * Single source of truth: shared/orderingContract.js
 * (this file previously held a byte-identical copy). Bonsai passes Lmax = 6 to computeSendOrder;
 * outdoor omits it (default 4). bonsaiV2.test.mjs asserts that every export here is the
 * same object as the outdoor export.
 */
export * from '../shared/orderingContract.js';
