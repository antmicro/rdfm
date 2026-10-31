/*
 * Copyright (c) 2026 Antmicro <www.antmicro.com>
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/**
 * Minimal typings for the UMD build of d3-svg-annotation.
 *
 * The published package (2.5.1) points `main`/`module` to files missing
 * from the tarball and ships no type definitions, so the bundled UMD
 * build is imported directly.
 */
declare module 'd3-svg-annotation/d3-annotation.js' {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    export const annotation: () => any;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    export const annotationXYThreshold: any;
}
