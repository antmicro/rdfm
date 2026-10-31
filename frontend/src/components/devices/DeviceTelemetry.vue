<!--
Copyright (c) 2026 Antmicro <www.antmicro.com>

SPDX-License-Identifier: Apache-2.0
-->

<!--
Component displaying the telemetry produced by a device: a chart of the
values recognized in the entries of the selected key, and the raw entries.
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

            <div v-else class="keys">
                <button
                    v-for="k in keys"
                    :key="k.key"
                    :class="['key', { selected: k.key == selectedKey }]"
                    @click="selectedKey = k.key"
                >
                    {{ k.key }}
                    <span class="count">{{ k.count }}</span>
                </button>
            </div>

            <div v-if="selectedKey !== null" class="panel">
                <div class="panel-header">
                    <p class="title">{{ selectedKey }}</p>
                    <p class="format">{{ formatLabel }}</p>
                </div>
                <TelemetryChart
                    v-if="parsed.series.length > 0"
                    :times="parsed.times"
                    :series="parsed.series"
                    :hidden="hiddenSeries"
                    :xLabel="xLabel"
                    :yLabel="yLabel"
                    :yDomain="yDomain"
                />
                <p v-else class="empty">
                    No numeric values recognized in these entries. Extract them with a regular
                    expression below.
                </p>
                <div class="regex">
                    <input
                        type="text"
                        v-model="regexInput"
                        spellcheck="false"
                        placeholder='Regular expression with a capture group, e.g. "usr":([0-9.]+)'
                    />
                    <button v-if="regexInput" class="action-button gray" @click="regexInput = ''">
                        Clear
                    </button>
                </div>
                <p v-if="regexError" class="regex-error">{{ regexError }}</p>
            </div>

            <div v-if="selectedKey !== null" class="panel entries">
                <div class="panel-header">
                    <p class="title">Latest entries</p>
                    <p class="format">
                        {{ latestEntries.length }} of {{ selectedRecords.length }}, newest first
                    </p>
                </div>
                <div class="table-wrapper">
                    <table>
                        <thead>
                            <tr>
                                <th>Device time</th>
                                <th>Received</th>
                                <th>Entry</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="r in latestEntries" :key="`${r.partition}:${r.offset}`">
                                <td class="time">{{ formatTime(r.device_timestamp) }}</td>
                                <td class="time">{{ formatTime(r.timestamp) }}</td>
                                <td class="entry">
                                    <code>{{ r.entry }}</code>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>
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
import { computed, defineComponent, onUnmounted, ref, watch } from 'vue';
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

        const selectedKey = ref<string | null>(null);
        watch(keys, () => {
            if (selectedKey.value !== null && byKey.value.has(selectedKey.value)) return;
            const names = keys.value.map((k) => k.key);
            selectedKey.value = PREFERRED_KEYS.find((k) => names.includes(k)) ?? names[0] ?? null;
        });

        const selectedRecords = computed(() =>
            selectedKey.value !== null ? (byKey.value.get(selectedKey.value) ?? []) : [],
        );

        const regexInput = ref('');
        const regex = computed<RegExp | string | null>(() => {
            if (!regexInput.value) return null;
            try {
                return new RegExp(regexInput.value);
            } catch (e) {
                return (e as Error).message;
            }
        });
        const regexError = computed(() => (typeof regex.value == 'string' ? regex.value : null));
        watch(selectedKey, () => (regexInput.value = ''));

        const parsed = computed<ParsedTelemetry>(() => {
            if (regex.value instanceof RegExp) {
                return parseWithRegex(selectedRecords.value, timeSource.value, regex.value);
            }
            return parseTelemetry(selectedRecords.value, timeSource.value);
        });

        const hiddenSeries = computed(() => constantSeriesNames(parsed.value));

        // The default loggers report usage percentages (CPU, memory, filesystem)
        const isPercent = computed(() => parsed.value.format == 'loggers-csv');
        const yLabel = computed(() => (isPercent.value ? 'Usage [%]' : 'Value'));
        const yDomain = computed<[number, number] | null>(() =>
            isPercent.value ? [0, 100] : null,
        );
        const xLabel = computed(() =>
            timeSource.value == TimeSource.Device ? 'Device time' : 'Time received by server',
        );

        const formatLabel = computed(() => {
            const p = parsed.value;
            if (p.format == 'none') return FORMAT_LABELS.none;
            return `${FORMAT_LABELS[p.format]} · ${p.times.length} samples`;
        });

        const latestEntries = computed(() =>
            selectedRecords.value.slice(-MAX_TABLE_ENTRIES).reverse(),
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
            selectedKey,
            selectedRecords,
            regexInput,
            regexError,
            parsed,
            hiddenSeries,
            xLabel,
            yLabel,
            yDomain,
            formatLabel,
            latestEntries,
            statusLine,
            formatTime,
        };
    },
});
</script>
