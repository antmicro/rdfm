<!--
Copyright (c) 2026 Antmicro <www.antmicro.com>

SPDX-License-Identifier: Apache-2.0
-->

<!--
Line chart of telemetry series, built with d3fc in the style of the
Zephelin trace viewer plots (https://github.com/antmicro/zephelin-trace-viewer):
a black plot area with gray axes, scroll to zoom and drag to pan the time
axis, and an annotation with the values at the hovered time.

Several charts can share the time axis: the parent passes the same `xExtent`
and binds `xView` (zoom) and `hoverTime` (hovered time) with v-model, so that
zooming, panning and hovering one of them applies to all.
-->

<template>
    <div class="telemetry-chart">
        <div class="chart" ref="container" :style="{ height: `${height}px` }"></div>
        <div class="chart-footer">
            <div class="legend" v-if="series.length > 1">
                <button
                    v-for="(s, i) in series"
                    :key="s.name"
                    :class="['legend-item', { off: hiddenNames.has(s.name) }]"
                    :title="hiddenNames.has(s.name) ? 'Show series' : 'Hide series'"
                    @click="toggleSeries(s.name)"
                >
                    <span class="swatch" :style="{ backgroundColor: colorOf(i) }"></span>
                    {{ s.name }}
                </button>
            </div>
            <p class="hint">
                Scroll to zoom, drag to pan, double-click to reset
                <button v-if="zoomed" class="reset" @click="resetZoom">Reset zoom</button>
            </p>
        </div>
    </div>
</template>

<style>
/* Not scoped: d3fc creates the chart elements outside of Vue */
.telemetry-chart {
    --plot-axis-color: #797979;
    --plot-annotation-color: #97979b;
    --plot-background: #000000;

    d3fc-group {
        d3fc-svg.x-axis,
        d3fc-svg.y-axis {
            path,
            line {
                stroke: var(--plot-axis-color);
            }
            text {
                fill: var(--plot-axis-color);
                font-size: 12px;
            }
        }

        .x-label,
        .y-label {
            color: var(--plot-axis-color);
            font-weight: 600;
            font-size: 14px;
            line-height: 18px;
        }

        .canvas-plot-area {
            background-color: var(--plot-background);
        }

        d3fc-svg.svg-plot-area {
            cursor: crosshair;

            /* Annotations should stay readable when close to the edge */
            overflow: visible !important;
            svg {
                overflow: visible;
            }

            .gridline {
                stroke: rgba(255, 255, 255, 0.08);
            }

            g.annotation {
                pointer-events: none;

                path {
                    stroke: var(--plot-annotation-color);
                }
                text {
                    fill: var(--plot-annotation-color);
                    font-size: 12px;
                    font-variant-numeric: tabular-nums;
                }
                .annotation-note-title {
                    fill: var(--gray-1000);
                }
                rect.annotation-note-bg {
                    fill-opacity: 1;
                    fill: var(--plot-background);
                    stroke: var(--gray-400);
                }
            }

            .hover-point {
                stroke: var(--plot-background);
                stroke-width: 2px;
                pointer-events: none;
            }
        }
    }

    .chart-footer {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        margin-top: 8px;
    }

    .legend {
        display: flex;
        flex-wrap: wrap;
        gap: 4px 12px;

        .legend-item {
            all: unset;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
            padding: 2px 4px;
            color: var(--gray-1000);
            font-family: monospace;
            font-size: 13px;

            &.off {
                opacity: 0.4;
                text-decoration: line-through;
            }
            .swatch {
                width: 14px;
                height: 3px;
                border-radius: 2px;
            }
        }
    }

    .hint {
        margin: 0;
        margin-left: auto;
        color: var(--gray-900);
        font-size: 12px;

        .reset {
            all: unset;
            cursor: pointer;
            margin-left: 8px;
            color: var(--accent-900);
        }
    }
}
</style>

<script lang="ts">
import { defineComponent, onBeforeUnmount, onMounted, ref, watch, type PropType } from 'vue';
import * as d3 from 'd3';
import * as fc from 'd3fc';
import { annotation, annotationXYThreshold } from 'd3-svg-annotation/d3-annotation.js';
import type { Series } from './telemetry';

/**
 * Zephelin trace viewer plot colors, reordered so that adjacent slots stay
 * distinguishable with color vision deficiencies.
 */
const PLOT_COLORS = [
    '#00E58D', // green
    '#0093E5', // blue
    '#E56000', // orange
    '#9E1FDA', // purple
    '#DE1135', // red
    '#E59700', // yellow
    '#007F8C', // teal
    '#159500', // lime
];
/** Series beyond the palette are not given generated colors */
const OVERFLOW_COLOR = '#878787';

/** Distance (px) of the annotation note from the hovered point */
const ANNOTATION_DX = 20;
const ANNOTATION_DY = 15;

type Point = { t: number; v: number };

type Annotation = {
    x: number;
    y: number;
    dx: number;
    dy: number;
    note: { title: string; label: string; wrapSplitter: string; bgPadding: number };
    subject: { y1: number; y2: number };
};

type ChartData = {
    series: Point[][];
    annotations: Annotation[];
    hover: Point[][];
};

const valueFormat = (v: number) => Number(v.toFixed(3)).toString();
const timeFormat = d3.timeFormat('%Y-%m-%d %H:%M:%S');

/**
 * Wraps d3-svg-annotation as a d3fc series (as in Zephelin's
 * series-annotation.ts), projecting data coordinates with the chart scales.
 */
/* eslint-disable @typescript-eslint/no-explicit-any */
const seriesSvgAnnotation = () => {
    const d3Annotation = annotation().type(annotationXYThreshold).notePadding(15);
    let xScale: any = d3.scaleLinear();
    let yScale: any = d3.scaleLinear();
    const join = fc.dataJoin('g', 'annotation');

    const series: any = (selection: d3.Selection<any, Annotation[], any, any>) => {
        selection.each((data, index, group) => {
            const projected = data.map((d) => ({ ...d, x: xScale(d.x), y: yScale(d.y) }));
            d3Annotation.annotations(projected);
            join(d3.select(group[index]), projected).call(d3Annotation);
            d3.select(group[index]).selectAll('rect.annotation-note-bg').attr('rx', 2);
        });
    };
    series.xScale = (...args: any[]) => (args.length ? ((xScale = args[0]), series) : xScale);
    series.yScale = (...args: any[]) => (args.length ? ((yScale = args[0]), series) : yScale);
    return series;
};

export default defineComponent({
    props: {
        /** Sample times, UNIX seconds, ascending, shared by all series */
        times: { type: Array as PropType<number[]>, required: true },
        series: { type: Array as PropType<Series[]>, required: true },
        /** Names of series which start hidden */
        hidden: { type: Array as PropType<string[]>, default: () => [] },
        xLabel: { type: String, default: 'Time' },
        yLabel: { type: String, default: 'Value' },
        /** Fixed Y axis domain, e.g. [0, 100] for percentages */
        yDomain: { type: Array as unknown as PropType<[number, number] | null>, default: null },
        /** Height of the chart in pixels */
        height: { type: Number, default: 320 },
        /**
         * Time range (UNIX millis) shown when not zoomed and the zoom is
         * limited to, instead of the range of the samples; to align charts
         */
        xExtent: { type: Array as unknown as PropType<[number, number] | null>, default: null },
        /** Zoomed time range (UNIX millis), null when not zoomed (v-model) */
        xView: { type: Array as unknown as PropType<[number, number] | null>, default: null },
        /** Hovered time (UNIX millis), null when not hovered (v-model) */
        hoverTime: { type: Number as PropType<number | null>, default: null },
    },
    emits: ['update:xView', 'update:hoverTime'],
    setup(props, { emit }) {
        const container = ref<HTMLDivElement | null>(null);
        const hiddenNames = ref(new Set<string>(props.hidden));
        const zoomed = ref(false);

        const colorOf = (i: number) => (i < PLOT_COLORS.length ? PLOT_COLORS[i] : OVERFLOW_COLOR);

        const xScale = d3.scaleTime();
        /** Domain the current zoom transform is relative to */
        const xScaleBase = d3.scaleTime();
        const yScale = d3.scaleLinear();

        let points: Point[][] = [];
        let hoverTime: number | null = props.hoverTime;
        /** Typical interval between samples, seconds */
        let sampleInterval = 0;
        /** Whether a zoom or pan gesture is in progress in this chart */
        let gesture = false;
        let chart: any = null;
        let plotArea: (Element & { __zoom?: d3.ZoomTransform }) | null = null;

        const dataExtent = (): [Date, Date] => {
            if (props.xExtent) {
                const [e0, e1] = props.xExtent;
                return [new Date(e0), new Date(e1 > e0 ? e1 : e0 + 1000)];
            }
            const t = props.times;
            if (t.length == 0) return [new Date(0), new Date(1000)];
            // A single sample still needs a non-empty domain
            const end = t.length > 1 ? t[t.length - 1] : t[0] + 1;
            return [new Date(t[0] * 1000), new Date(end * 1000)];
        };

        const visibleIndices = () =>
            props.series
                .map((s, i) => i)
                .filter((i) => !hiddenNames.value.has(props.series[i].name));

        const updateYDomain = () => {
            if (props.yDomain) {
                yScale.domain(props.yDomain);
                return;
            }
            const visible = visibleIndices().flatMap((i) => points[i]);
            const domain = fc
                .extentLinear()
                .pad([0.1, 0.1])
                .accessors([(p: Point) => p.v])(
                visible.length
                    ? visible
                    : [
                          { t: 0, v: 0 },
                          { t: 0, v: 1 },
                      ],
            );
            yScale.domain(domain[0] == domain[1] ? [domain[0] - 1, domain[1] + 1] : domain);
        };

        const annotationFor = (index: number): Annotation | null => {
            const visible = visibleIndices().filter((i) => props.series[i].values[index] !== null);
            if (visible.length == 0) return null;

            const t = props.times[index] * 1000;
            const values = visible.map((i) => props.series[i].values[index] as number);
            const label = visible
                .map((i, j) => `${props.series[i].name}: ${valueFormat(values[j])}`)
                .join('\n');
            const anchorY = Math.max(...values);

            const [x0, x1] = xScale.domain().map(Number);
            const [y0, y1] = yScale.domain();
            return {
                x: t,
                y: anchorY,
                dx: t < (x0 + x1) / 2 ? ANNOTATION_DX : -ANNOTATION_DX,
                dy: (anchorY - y0) / (y1 - y0) >= 0.5 ? ANNOTATION_DY : -ANNOTATION_DY,
                note: {
                    title: timeFormat(new Date(t)),
                    label,
                    wrapSplitter: '\n',
                    bgPadding: 5,
                },
                // Threshold line across the whole plot height
                subject: { y1: yScale(y0), y2: yScale(y1) },
            };
        };

        /**
         * Index of the sample shown for the hovered time: the nearest one,
         * unless it is far from that time (when another chart is hovered)
         */
        const hoverIndexFor = (ms: number | null) => {
            if (ms === null || props.times.length == 0) return null;
            const t = ms / 1000;
            const i = d3.bisectLeft(props.times, t);
            const nearest =
                i == 0
                    ? 0
                    : i >= props.times.length || t - props.times[i - 1] < props.times[i] - t
                      ? i - 1
                      : i;
            const [d0, d1] = xScale.domain().map(Number);
            const tolerance = Math.max(((d1 - d0) / 1000) * 0.015, 2 * sampleInterval);
            return Math.abs(props.times[nearest] - t) <= tolerance ? nearest : null;
        };

        const chartData = (): ChartData => {
            const hoverIndex = hoverIndexFor(hoverTime);
            if (hoverIndex !== null) syncRanges();
            const ann = hoverIndex !== null ? annotationFor(hoverIndex) : null;
            const t = hoverIndex !== null ? props.times[hoverIndex] * 1000 : 0;
            return {
                series: points.map((p, i) =>
                    hiddenNames.value.has(props.series[i].name) ? [] : p,
                ),
                annotations: ann ? [ann] : [],
                hover: props.series.map((s) => {
                    const v = hoverIndex !== null ? s.values[hoverIndex] : null;
                    return v === null || hiddenNames.value.has(s.name) ? [] : [{ t, v }];
                }),
            };
        };

        const redraw = () => {
            if (!container.value || !chart) return;
            d3.select(container.value).datum(chartData()).call(chart);
        };

        /**
         * Sets the pixel ranges of the X scales from the plot area size.
         * d3fc only sets them while measuring for a redraw, and other chart
         * elements can be measured in between, so event handlers can't rely
         * on the range left by the last measurement.
         */
        const syncRanges = () => {
            const rect = plotArea?.getBoundingClientRect();
            if (!rect?.width || !rect?.height) return;
            xScale.range([0, rect.width]);
            xScaleBase.range([0, rect.width]);
            yScale.range([rect.height, 0]);
        };

        const nearestIndex = (pixelX: number) => {
            if (props.times.length == 0) return null;
            syncRanges();
            const t = xScale.invert(pixelX).getTime() / 1000;
            const i = d3.bisectLeft(props.times, t);
            if (i == 0) return 0;
            if (i >= props.times.length) return props.times.length - 1;
            return t - props.times[i - 1] < props.times[i] - t ? i - 1 : i;
        };

        const setHover = (ms: number | null) => {
            if (ms === hoverTime) return;
            hoverTime = ms;
            emit('update:hoverTime', ms);
            redraw();
        };

        /** Shows the given time range, or the whole extent if null */
        const applyView = (view: [number, number] | null) => {
            const [min, max] = dataExtent();
            if (view) {
                const span = Math.min(view[1] - view[0], max.getTime() - min.getTime());
                let [d0, d1] = [view[0], view[0] + span];
                if (d0 < min.getTime()) [d0, d1] = [min.getTime(), min.getTime() + span];
                if (d1 > max.getTime()) [d0, d1] = [max.getTime() - span, max.getTime()];
                xScale.domain([new Date(d0), new Date(d1)]);
                zoomed.value = d0 > min.getTime() || d1 < max.getTime();
            } else {
                xScale.domain([min, max]);
                zoomed.value = false;
            }
            xScaleBase.domain(xScale.domain());
            if (plotArea) plotArea.__zoom = d3.zoomIdentity;
        };

        const zoom = d3
            .zoom<Element, unknown>()
            .on('start', () => {
                gesture = true;
            })
            .on('zoom', (event: d3.D3ZoomEvent<Element, unknown>) => {
                const [min, max] = dataExtent();
                syncRanges();
                let [d0, d1] = event.transform.rescaleX(xScaleBase).domain();
                // Keep the view within the data
                const span = Math.min(d1.getTime() - d0.getTime(), max.getTime() - min.getTime());
                if (d0 < min) [d0, d1] = [min, new Date(min.getTime() + span)];
                if (d1 > max) [d0, d1] = [new Date(max.getTime() - span), max];
                xScale.domain([d0, d1]);
                zoomed.value = d0 > min || d1 < max;
                emit('update:xView', zoomed.value ? [d0.getTime(), d1.getTime()] : null);
                redraw();
            })
            .on('end', () => {
                gesture = false;
                // Make further zooming relative to the current view
                xScaleBase.domain(xScale.domain());
                if (plotArea) plotArea.__zoom = d3.zoomIdentity;
            });

        const resetZoom = () => {
            applyView(null);
            emit('update:xView', null);
            redraw();
        };

        const createChart = () => {
            const lineSeries = props.series.map((_, i) =>
                fc
                    .seriesCanvasLine()
                    .crossValue((p: Point) => p.t)
                    .mainValue((p: Point) => p.v)
                    .decorate((ctx: CanvasRenderingContext2D) => {
                        ctx.strokeStyle = colorOf(i);
                        ctx.lineWidth = 1.5;
                    }),
            );
            const gridlines = fc
                .annotationSvgGridline()
                .xTicks(0)
                .yDecorate((sel: d3.Selection<any, any, any, any>) =>
                    sel.classed('gridline', true),
                );
            const hoverPoints = props.series.map((_, i) =>
                fc
                    .seriesSvgPoint()
                    .crossValue((p: Point) => p.t)
                    .mainValue((p: Point) => p.v)
                    .size(64)
                    .decorate((sel: d3.Selection<any, any, any, any>) =>
                        sel.classed('hover-point', true).attr('fill', colorOf(i)),
                    ),
            );
            const svgSeries = [gridlines, ...hoverPoints, seriesSvgAnnotation()];

            const pointer = fc.pointer().on('point', ([coord]: { x: number; y: number }[]) => {
                const index = coord ? nearestIndex(coord.x) : null;
                setHover(index === null ? null : props.times[index] * 1000);
            });

            chart = fc
                .chartCartesian({
                    xScale,
                    yScale,
                    xAxis: { bottom: fc.axisBottom },
                    yAxis: { left: fc.axisLeft },
                })
                .yOrient('left')
                .xLabel(props.xLabel)
                .yLabel(props.yLabel)
                .yTicks(5)
                .canvasPlotArea(
                    fc
                        .seriesCanvasMulti()
                        .series(lineSeries)
                        .mapping((d: ChartData, i: number) => d.series[i]),
                )
                .svgPlotArea(
                    fc
                        .seriesSvgMulti()
                        .series(svgSeries)
                        .mapping((d: ChartData, i: number) => {
                            if (i == 0) return d.series;
                            if (i <= hoverPoints.length) return d.hover[i - 1];
                            return d.annotations;
                        }),
                )
                .decorate((sel: d3.Selection<any, any, any, any>) => {
                    sel.enter()
                        .select<Element>('d3fc-svg.svg-plot-area')
                        .call(zoom)
                        .on('dblclick.zoom', null)
                        .on('dblclick', resetZoom)
                        .call(pointer)
                        .on('mouseleave', () => setHover(null));
                });

            if (container.value) d3.select(container.value).selectAll('*').remove();
            redraw();
            plotArea = container.value?.querySelector('d3fc-svg.svg-plot-area') ?? null;
        };

        /** Updates the chart with new data, keeping zoom unless the series changed */
        let seriesKey = '';
        const update = () => {
            points = props.series.map((s) =>
                s.values.flatMap((v, i) => (v === null ? [] : [{ t: props.times[i] * 1000, v }])),
            );
            const key = props.series.map((s) => s.name).join('\u0000');
            const intervals = props.times.slice(1).map((t, i) => t - props.times[i]);
            sampleInterval = intervals.length ? (d3.median(intervals) ?? 0) : 0;
            if (key != seriesKey) {
                seriesKey = key;
                hiddenNames.value = new Set(props.hidden);
                createChart();
                applyView(props.xView);
            } else if (!zoomed.value) {
                applyView(null);
            }
            updateYDomain();
            redraw();
        };

        const toggleSeries = (name: string) => {
            const next = new Set(hiddenNames.value);
            if (next.has(name)) next.delete(name);
            else next.add(name);
            hiddenNames.value = next;
            updateYDomain();
            redraw();
        };

        let resizeObserver: ResizeObserver | null = null;
        onMounted(() => {
            update();
            resizeObserver = new ResizeObserver(() => redraw());
            if (container.value) resizeObserver.observe(container.value);
        });
        onBeforeUnmount(() => {
            resizeObserver?.disconnect();
            chart = null;
        });

        watch(() => [props.times, props.series, props.yDomain, props.xExtent], update);
        watch(
            () => props.xView,
            (view) => {
                // The chart being zoomed already shows the view it reported
                if (gesture) return;
                applyView(view);
                redraw();
            },
        );
        watch(
            () => props.hoverTime,
            (ms) => {
                if (ms === hoverTime) return;
                hoverTime = ms;
                redraw();
            },
        );

        return { container, hiddenNames, zoomed, colorOf, toggleSeries, resetZoom };
    },
});
/* eslint-enable @typescript-eslint/no-explicit-any */
</script>
