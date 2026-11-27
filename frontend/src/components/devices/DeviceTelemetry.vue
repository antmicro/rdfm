<!--
Copyright (c) 2026 Antmicro <www.antmicro.com>

SPDX-License-Identifier: Apache-2.0
-->

<!--
Component displaying the telemetry produced by a device: charts of the values
recognized in the entries of the selected keys, and the raw entries.
Several keys can be selected; their charts share the time axis, so zooming,
panning and hovering one of them applies to all of them.
New records are polled while the component is shown.
-->

<template>
    <div class="telemetry">
        <div class="toolbar">
            <div class="segmented" role="group" aria-label="Time window">
                <button
                    v-for="w in WINDOWS"
                    :key="w.minutes"
                    :class="{ selected: windowMinutes == w.minutes }"
                    @click="windowMinutes = w.minutes"
                >
                    {{ w.label }}
                </button>
            </div>
            <label class="select">
                Time axis
                <select v-model="timeSource">
                    <option :value="TimeSource.Device">Device clock</option>
                    <option :value="TimeSource.Received">Received by server</option>
                </select>
            </label>
            <button class="action-button gray" @click="live = !live">
                {{ live ? 'Pause' : 'Resume' }}
            </button>
            <span class="status-line">
                <span
                    :class="['live-dot', { active: live && status == TelemetryStatus.Ok }]"
                ></span>
                {{ statusLine }}
            </span>
        </div>

        <div v-if="status == TelemetryStatus.NoTopic" class="notice">
            This device has not sent any telemetry yet. Telemetry has to be enabled in the device
            client configuration (<code>TelemetryEnable</code>).
        </div>
        <div v-else-if="status == TelemetryStatus.Unavailable" class="notice">
            Telemetry is not available: the server does not have the Kafka integration enabled.
        </div>
        <div v-else-if="status == TelemetryStatus.Error" class="notice error">
            Failed to fetch telemetry, retrying...
        </div>

        <template v-if="status == TelemetryStatus.Ok">
            <div v-if="keys.length == 0 && !loading" class="notice">
                No telemetry received in the selected time window.
            </div>

            <template v-else>
                <div class="keys-bar">
                    <div class="keys" role="group" aria-label="Keys to chart">
                        <button
                            v-for="k in keys"
                            :key="k.key"
                            :class="['key', { selected: selectedKeys.includes(k.key) }]"
                            :aria-pressed="selectedKeys.includes(k.key)"
                            title="Show or hide the chart of this key"
                            @click="toggleKey(k.key)"
                        >
                            {{ k.key }}
                            <span class="count">{{ k.count }}</span>
                        </button>
                    </div>
                    <div class="keys-actions" v-if="keys.length > 1">
                        <button
                            class="link"
                            title="Chart all keys with numeric values"
                            @click="selectAll"
                        >
                            All
                        </button>
                        <button class="link" @click="selectNone">None</button>
                        <div
                            v-if="selectedKeys.length > 1"
                            class="segmented small"
                            role="group"
                            aria-label="Layout"
                        >
                            <button
                                v-for="c in [1, 2]"
                                :key="c"
                                :class="{ selected: columns == c }"
                                :title="c == 1 ? 'One chart per row' : 'Two charts per row'"
                                @click="columns = c"
                            >
                                {{ c == 1 ? '1 column' : '2 columns' }}
                            </button>
                        </div>
                    </div>
                </div>

                <p v-if="selectedKeys.length == 0" class="notice">
                    Select one or more keys to chart their values.
                </p>

                <div
                    v-else
                    :class="['panels', { 'two-columns': columns == 2 && selectedKeys.length > 1 }]"
                >
                    <div v-for="key in selectedKeys" :key="key" class="panel">
                        <div class="panel-header">
                            <p class="title">{{ key }}</p>
                            <p class="format">{{ formatLabel(parsedByKey.get(key)!) }}</p>
                            <div class="panel-actions">
                                <button
                                    :class="['link', { active: regexOpen[key] }]"
                                    title="Extract values with a regular expression"
                                    @click="regexOpen[key] = !regexOpen[key]"
                                >
                                    Regex
                                </button>
                                <button
                                    class="link"
                                    title="Hide this chart"
                                    :aria-label="`Hide the chart of ${key}`"
                                    @click="toggleKey(key)"
                                >
                                    ✕
                                </button>
                            </div>
                        </div>
                        <TelemetryChart
                            v-if="parsedByKey.get(key)!.series.length > 0"
                            :times="parsedByKey.get(key)!.times"
                            :series="parsedByKey.get(key)!.series"
                            :hidden="hiddenSeries(parsedByKey.get(key)!)"
                            :xLabel="xLabel"
                            :yLabel="yLabel(parsedByKey.get(key)!)"
                            :yDomain="yDomain(parsedByKey.get(key)!)"
                            :height="chartHeight"
                            :xExtent="xExtent"
                            v-model:xView="xView"
                            v-model:hoverTime="hoverTime"
                        />
                        <p v-else class="empty">
                            No numeric values recognized in these entries. Extract them with a
                            regular expression.
                        </p>
                        <template v-if="regexOpen[key] || parsedByKey.get(key)!.series.length == 0">
                            <div class="regex">
                                <input
                                    type="text"
                                    v-model="regexInputs[key]"
                                    spellcheck="false"
                                    placeholder='Regular expression with a capture group, e.g. "usr":([0-9.]+)'
                                />
                                <button
                                    v-if="regexInputs[key]"
                                    class="action-button gray"
                                    @click="regexInputs[key] = ''"
                                >
                                    Clear
                                </button>
                            </div>
                            <p v-if="regexError(key)" class="regex-error">
                                {{ regexError(key) }}
                            </p>
                        </template>
                    </div>
                </div>

                <div v-if="selectedKeys.length > 0" class="panel entries">
                    <div class="panel-header">
                        <p class="title">Latest entries</p>
                        <p class="format">
                            {{ latestEntries.length }} of {{ selectedRecordCount }}, newest first
                        </p>
                    </div>
                    <div class="table-wrapper">
                        <table>
                            <thead>
                                <tr>
                                    <th>Device time</th>
                                    <th>Received</th>
                                    <th v-if="selectedKeys.length > 1">Key</th>
                                    <th>Entry</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="r in latestEntries" :key="`${r.partition}:${r.offset}`">
                                    <td class="time">{{ formatTime(r.device_timestamp) }}</td>
                                    <td class="time">{{ formatTime(r.timestamp) }}</td>
                                    <td v-if="selectedKeys.length > 1" class="key-name">
                                        {{ r.key }}
                                    </td>
                                    <td class="entry">
                                        <code>{{ r.entry }}</code>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </template>
        </template>
    </div>
</template>

<style scoped>
.telemetry {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;

    .action-button {
        padding: 0.5em 0.9em;
    }
}

.segmented {
    display: flex;
    border: 2px solid var(--gray-400);
    border-radius: 5px;
    overflow: hidden;

    button {
        all: unset;
        cursor: pointer;
        padding: 0.5em 0.9em;
        color: var(--gray-900);
        background-color: var(--gray-100);

        &:not(:last-child) {
            border-right: 1px solid var(--gray-400);
        }
        &:hover {
            background-color: var(--gray-200);
        }
        &.selected {
            color: var(--gray-1000);
            background-color: var(--gray-400);
        }
    }
}

.select {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--gray-900);

    select {
        background-color: var(--gray-100);
        color: var(--gray-1000);
        border: 2px solid var(--gray-400);
        border-radius: 5px;
        padding: 0.45em;
    }
}

.status-line {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--gray-900);
    font-size: 13px;
    font-variant-numeric: tabular-nums;
}

.live-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background-color: var(--gray-500);

    &.active {
        background-color: var(--success);
    }
}

.notice {
    color: var(--gray-900);
    border: 1px dashed var(--gray-400);
    border-radius: 5px;
    padding: 16px;

    &.error {
        color: var(--destructive-900);
        border-color: var(--destructive-400);
    }
}

.segmented.small button {
    padding: 0.3em 0.7em;
    font-size: 13px;
}

.link {
    all: unset;
    cursor: pointer;
    color: var(--gray-900);
    font-size: 13px;
    padding: 2px 4px;

    &:hover,
    &.active {
        color: var(--accent-900);
    }
}

.keys-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 16px;
}

.keys-actions {
    display: flex;
    align-items: center;
    gap: 8px;
}

.panels {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;

    &.two-columns {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    @media (max-width: 1100px) {
        &.two-columns {
            grid-template-columns: minmax(0, 1fr);
        }
    }
}

.keys {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;

    .key {
        all: unset;
        cursor: pointer;
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 0.4em 0.8em;
        border: 1px solid var(--gray-400);
        border-radius: 5px;
        color: var(--gray-1000);
        font-family: monospace;

        &:hover {
            background-color: var(--gray-200);
        }
        &.selected {
            border-color: var(--accent-600);
            background-color: var(--accent-100);
        }
        .count {
            color: var(--gray-900);
            font-size: 12px;
        }
    }
}

.panel {
    border: 1px solid var(--gray-400);
    border-radius: 5px;
    padding: 12px 16px;

    .panel-header {
        display: flex;
        align-items: baseline;
        gap: 12px;
        margin-bottom: 8px;

        p {
            margin: 0;
        }
        .title {
            color: var(--gray-1000);
            font-family: monospace;
            font-size: 15px;
        }
        .format {
            color: var(--gray-900);
            font-size: 13px;
        }
        .panel-actions {
            display: flex;
            gap: 4px;
            margin-left: auto;
        }
    }

    .empty {
        color: var(--gray-900);
    }
}

.regex {
    display: flex;
    gap: 8px;
    margin-top: 12px;

    input {
        flex: 1;
        min-width: 0;
        background-color: var(--background-100);
        color: var(--gray-1000);
        border: 1px solid var(--gray-400);
        border-radius: 5px;
        padding: 0.6em;
        font-family: monospace;
    }
    .action-button {
        padding: 0.5em 0.9em;
    }
}

.regex-error {
    color: var(--destructive-900);
    margin: 6px 0 0 0;
    font-size: 13px;
}

.entries .table-wrapper {
    max-height: 420px;
    overflow: auto;

    table {
        width: 100%;
        border-collapse: collapse;
        font-size: 13px;
    }
    th {
        position: sticky;
        top: 0;
        text-align: left;
        color: var(--gray-900);
        background-color: var(--background-200);
        padding: 6px 8px;
        font-weight: normal;
    }
    td {
        border-top: 1px solid var(--gray-400);
        padding: 4px 8px;
        vertical-align: top;
    }
    td.key-name {
        white-space: nowrap;
        font-family: monospace;
        color: var(--gray-1000);
    }
    td.time {
        white-space: nowrap;
        color: var(--gray-900);
        font-variant-numeric: tabular-nums;
    }
    td.entry code {
        font-family: monospace;
        white-space: pre-wrap;
        word-break: break-all;
        color: var(--gray-1000);
    }
}
</style>

<script lang="ts">
import { computed, defineComponent, onUnmounted, reactive, ref, watch } from 'vue';
import { POLL_INTERVAL } from '../../common/utils';
import TelemetryChart from './TelemetryChart.vue';
import {
    TelemetryStatus,
    TimeSource,
    constantSeriesNames,
    fetchTelemetryPage,
    parseTelemetry,
    parseWithRegex,
    type ParsedTelemetry,
    type TelemetryRecord,
} from './telemetry';

const WINDOWS = [
    { label: '15m', minutes: 15 },
    { label: '1h', minutes: 60 },
    { label: '6h', minutes: 360 },
    { label: '24h', minutes: 1440 },
];

const PAGE_LIMIT = 5000;
/** Pages fetched when (re)loading a window, and in one poll */
const MAX_INITIAL_PAGES = 40;
const MAX_POLL_PAGES = 5;
/** Raw entries shown in the table */
const MAX_TABLE_ENTRIES = 300;
/** Keys preferred for the initial selection */
const PREFERRED_KEYS = ['CPU', 'MEM', 'FS'];
/** Browser storage of the selected keys and the layout, shared by all devices */
const SELECTED_KEYS_STORAGE = 'rdfm.telemetry.selectedKeys';
const COLUMNS_STORAGE = 'rdfm.telemetry.columns';
/** Chart heights for one and two charts per row */
const CHART_HEIGHT = 320;
const CHART_HEIGHT_COMPACT = 240;

/** localStorage access that works when storage is unavailable (e.g. blocked) */
function loadSetting<T>(name: string, fallback: T): T {
    try {
        const value = localStorage.getItem(name);
        return value === null ? fallback : (JSON.parse(value) as T);
    } catch {
        return fallback;
    }
}
function saveSetting(name: string, value: unknown) {
    try {
        localStorage.setItem(name, JSON.stringify(value));
    } catch {
        // Not remembering the setting is fine
    }
}

const FORMAT_LABELS: Record<ParsedTelemetry['format'], string> = {
    'loggers-csv': 'RDFM loggers output',
    number: 'numeric values',
    json: 'JSON, numeric fields',
    regex: 'values extracted with the regular expression',
    none: 'not recognized',
};

const dateFormat = new Intl.DateTimeFormat(undefined, {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
});

export default defineComponent({
    components: { TelemetryChart },
    props: {
        macAddress: { type: String, required: true },
    },
    setup(props) {
        const windowMinutes = ref(60);
        const timeSource = ref<TimeSource>(TimeSource.Device);
        const live = ref(true);

        const status = ref<TelemetryStatus>(TelemetryStatus.Ok);
        const loading = ref(true);
        const lastUpdate = ref<Date | null>(null);
        const records = ref<TelemetryRecord[]>([]);
        let cursor: string | undefined;
        // Invalidates in-flight requests when the window is reloaded
        let generation = 0;
        let polling = false;

        const windowStart = () => Date.now() - windowMinutes.value * 60 * 1000;

        /** Fetches pages until caught up; returns false if superseded */
        const fetchPages = async (gen: number, maxPages: number) => {
            for (let i = 0; i < maxPages; i++) {
                const result = await fetchTelemetryPage(props.macAddress, {
                    since: windowStart(),
                    cursor,
                    limit: PAGE_LIMIT,
                });
                if (gen != generation) return false;

                status.value = result.status;
                if (!result.page) return true;

                cursor = result.page.cursor;
                if (result.page.records.length > 0) {
                    records.value = records.value.concat(result.page.records);
                }
                if (!result.page.has_more) break;
            }
            lastUpdate.value = new Date();
            return true;
        };

        const pruneOld = () => {
            const start = windowStart();
            if (records.value.length > 0 && records.value[0].timestamp < start) {
                records.value = records.value.filter((r) => r.timestamp >= start);
            }
        };

        const reload = async () => {
            const gen = ++generation;
            loading.value = true;
            records.value = [];
            cursor = undefined;
            await fetchPages(gen, MAX_INITIAL_PAGES);
            if (gen == generation) loading.value = false;
        };

        const poll = async () => {
            if (!live.value || loading.value || polling) return;
            polling = true;
            try {
                await fetchPages(generation, MAX_POLL_PAGES);
                pruneOld();
            } finally {
                polling = false;
            }
        };

        reload();
        const interval = setInterval(poll, POLL_INTERVAL);
        onUnmounted(() => {
            generation++;
            clearInterval(interval);
        });
        watch(windowMinutes, reload);
        watch(live, (isLive) => {
            if (isLive) poll();
        });

        const byKey = computed(() => {
            const map = new Map<string, TelemetryRecord[]>();
            for (const r of records.value) {
                const key = r.key ?? '(no key)';
                if (!map.has(key)) map.set(key, []);
                map.get(key)!.push(r);
            }
            return map;
        });

        const keys = computed(() =>
            [...byKey.value.entries()]
                .map(([key, recs]) => ({ key, count: recs.length }))
                .sort((a, b) => a.key.localeCompare(b.key)),
        );

        /** Selected keys, in the order their charts are shown */
        const storedKeys = loadSetting<unknown>(SELECTED_KEYS_STORAGE, []);
        const selectedKeys = ref<string[]>(
            Array.isArray(storedKeys) ? storedKeys.filter((k) => typeof k == 'string') : [],
        );
        const columns = ref<1 | 2>(loadSetting<number>(COLUMNS_STORAGE, 1) == 2 ? 2 : 1);
        watch(selectedKeys, (k) => saveSetting(SELECTED_KEYS_STORAGE, k));
        watch(columns, (c) => saveSetting(COLUMNS_STORAGE, c));

        // Once loaded, show a default key if none of the selected ones were
        // received, until keys are picked. Keys missing in the window are
        // kept selected, they may still arrive, but are not charted.
        const shownKeys = computed(() => selectedKeys.value.filter((k) => byKey.value.has(k)));
        let picked = false;
        watch([keys, loading], () => {
            if (picked || loading.value || shownKeys.value.length > 0) return;
            if (keys.value.length == 0) return;
            const names = keys.value.map((k) => k.key);
            selectedKeys.value = [PREFERRED_KEYS.find((k) => names.includes(k)) ?? names[0]];
        });

        const toggleKey = (key: string) => {
            picked = true;
            selectedKeys.value = selectedKeys.value.includes(key)
                ? selectedKeys.value.filter((k) => k != key)
                : [...selectedKeys.value, key];
        };
        const selectNone = () => {
            picked = true;
            selectedKeys.value = [];
        };
        /** Selects all the keys with values that can be charted */
        const selectAll = () => {
            picked = true;
            const chartable = keys.value
                .map((k) => k.key)
                .filter(
                    (k) =>
                        !shownKeys.value.includes(k) &&
                        parseTelemetry(byKey.value.get(k) ?? [], timeSource.value).series.length >
                            0,
                );
            selectedKeys.value = [...shownKeys.value, ...chartable];
        };

        const regexInputs = reactive<Record<string, string>>({});
        const regexOpen = reactive<Record<string, boolean>>({});
        const regexOf = (key: string): RegExp | string | null => {
            const input = regexInputs[key];
            if (!input) return null;
            try {
                return new RegExp(input);
            } catch (e) {
                return (e as Error).message;
            }
        };
        const regexError = (key: string) => {
            const regex = regexOf(key);
            return typeof regex == 'string' ? regex : null;
        };

        const parsedByKey = computed(() => {
            const map = new Map<string, ParsedTelemetry>();
            for (const key of shownKeys.value) {
                const recs = byKey.value.get(key) ?? [];
                const regex = regexOf(key);
                map.set(
                    key,
                    regex instanceof RegExp
                        ? parseWithRegex(recs, timeSource.value, regex)
                        : parseTelemetry(recs, timeSource.value),
                );
            }
            return map;
        });

        /** Time range of all the charted samples, shared by the charts */
        const xExtent = computed<[number, number] | null>(() => {
            let min = Infinity;
            let max = -Infinity;
            for (const p of parsedByKey.value.values()) {
                if (p.times.length == 0) continue;
                min = Math.min(min, p.times[0]);
                max = Math.max(max, p.times[p.times.length - 1]);
            }
            return min <= max ? [min * 1000, max * 1000] : null;
        });
        /** Zoomed time range and hovered time, shared by the charts */
        const xView = ref<[number, number] | null>(null);
        const hoverTime = ref<number | null>(null);
        watch([windowMinutes, timeSource], () => {
            xView.value = null;
            hoverTime.value = null;
        });

        const hiddenSeries = (p: ParsedTelemetry) => constantSeriesNames(p);
        // The default loggers report usage percentages (CPU, memory, filesystem)
        const isPercent = (p: ParsedTelemetry) => p.format == 'loggers-csv';
        const yLabel = (p: ParsedTelemetry) => (isPercent(p) ? 'Usage [%]' : 'Value');
        const yDomain = (p: ParsedTelemetry): [number, number] | null =>
            isPercent(p) ? [0, 100] : null;
        const xLabel = computed(() =>
            timeSource.value == TimeSource.Device ? 'Device time' : 'Time received by server',
        );
        const chartHeight = computed(() =>
            columns.value == 2 && shownKeys.value.length > 1 ? CHART_HEIGHT_COMPACT : CHART_HEIGHT,
        );

        const formatLabel = (p: ParsedTelemetry) => {
            if (p.format == 'none') return FORMAT_LABELS.none;
            return `${FORMAT_LABELS[p.format]} · ${p.times.length} samples`;
        };

        const selectedRecords = computed(() =>
            shownKeys.value.flatMap((k) => byKey.value.get(k) ?? []),
        );
        const selectedRecordCount = computed(() => selectedRecords.value.length);

        const latestEntries = computed(() =>
            [...selectedRecords.value]
                .sort((a, b) => b.timestamp - a.timestamp || b.offset - a.offset)
                .slice(0, MAX_TABLE_ENTRIES),
        );

        const statusLine = computed(() => {
            if (loading.value) return 'Loading...';
            if (!lastUpdate.value) return '';
            const when = lastUpdate.value.toLocaleTimeString();
            return `${records.value.length} records · updated ${when}${live.value ? '' : ' · paused'}`;
        });

        const formatTime = (ms: number | null) => (ms === null ? '–' : dateFormat.format(ms));

        return {
            WINDOWS,
            TimeSource,
            TelemetryStatus,
            windowMinutes,
            timeSource,
            live,
            status,
            loading,
            keys,
            selectedKeys: shownKeys,
            columns,
            toggleKey,
            selectAll,
            selectNone,
            regexInputs,
            regexOpen,
            regexError,
            parsedByKey,
            xExtent,
            xView,
            hoverTime,
            hiddenSeries,
            xLabel,
            yLabel,
            yDomain,
            chartHeight,
            formatLabel,
            selectedRecordCount,
            latestEntries,
            statusLine,
            formatTime,
        };
    },
});
</script>
