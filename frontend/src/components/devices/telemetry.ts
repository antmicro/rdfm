/*
 * Copyright (c) 2026 Antmicro <www.antmicro.com>
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/**
 * Module for fetching device telemetry records and turning them into
 * chartable series.
 *
 * Telemetry entries are free-form lines captured from logger processes on
 * the device. Several formats are recognized:
 *   * the CSV output of the default RDFM loggers (tools/loggers), where a
 *     header line (`cpu:all,tags`) is followed by one value line per second
 *     of the run (`12.5,"{}"`), all captured at the end of the run,
 *   * plain numbers, one per entry,
 *   * JSON objects, whose numeric leaves become series,
 *   * anything else, with a user-provided regular expression.
 */

import { StatusCodes } from 'http-status-codes';
import { DEVICE_TELEMETRY_ENDPOINT, fetchWrapper } from '../../common/utils';

export type TelemetryRecord = {
    partition: number;
    offset: number;
    key: string | null;
    /** Kafka timestamp of the record, UNIX millis */
    timestamp: number;
    /** Time at which the device captured the entry, UNIX millis */
    device_timestamp: number | null;
    entry: string;
};

export type TelemetryPage = {
    topic: string;
    records: TelemetryRecord[];
    cursor: string;
    has_more: boolean;
};

export enum TelemetryStatus {
    Ok,
    /** The device did not lease a topic yet */
    NoTopic,
    /** The server does not have the Kafka integration enabled */
    Unavailable,
    Error,
}

export type TelemetryFetchResult = {
    status: TelemetryStatus;
    page?: TelemetryPage;
};

/**
 * Request specified in
 * https://antmicro.github.io/rdfm/api.html#get--api-v1-pubsub-device-(string-mac_address)-records
 */
export const fetchTelemetryPage = async (
    macAddress: string,
    params: { since?: number; cursor?: string; limit?: number },
): Promise<TelemetryFetchResult> => {
    const query = new URLSearchParams();
    if (params.cursor) query.set('cursor', params.cursor);
    else if (params.since !== undefined) query.set('since', String(Math.floor(params.since)));
    if (params.limit !== undefined) query.set('limit', String(params.limit));

    const out = await fetchWrapper(`${DEVICE_TELEMETRY_ENDPOINT(macAddress)}?${query}`, 'GET');
    if (out.code == StatusCodes.NO_CONTENT) return { status: TelemetryStatus.NoTopic };
    if (out.code == StatusCodes.NOT_FOUND) return { status: TelemetryStatus.Unavailable };
    if (!out.success) return { status: TelemetryStatus.Error };
    return { status: TelemetryStatus.Ok, page: out.data as TelemetryPage };
};

export enum TimeSource {
    Device = 'device',
    Received = 'received',
}

export const recordTime = (r: TelemetryRecord, source: TimeSource) =>
    source == TimeSource.Device && r.device_timestamp !== null ? r.device_timestamp : r.timestamp;

export type Series = {
    name: string;
    values: (number | null)[];
};

export type ParsedTelemetry = {
    /** Which parser produced the series */
    format: 'loggers-csv' | 'number' | 'json' | 'regex' | 'none';
    /** Sample times, UNIX seconds, ascending */
    times: number[];
    series: Series[];
};

const NO_SERIES: ParsedTelemetry = { format: 'none', times: [], series: [] };

/** Header of the default loggers: `col,col,...,tags` */
const LOGGERS_HEADER_REGEX = /^(?:[^,"]+,)+tags$/;
const NUMBER_REGEX = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/;

const isNumber = (s: string) => NUMBER_REGEX.test(s.trim());

/** Interval between value lines in a default loggers run */
const LOGGERS_SAMPLE_INTERVAL_MS = 1000;

/**
 * Builds a table of series from samples, aligning them on a common,
 * sorted time axis (as required by uPlot).
 */
const toSeries = (samples: { t: number; values: Map<string, number> }[], names: string[]) => {
    samples.sort((a, b) => a.t - b.t);
    return {
        times: samples.map((s) => s.t / 1000),
        series: names.map((name) => ({
            name,
            values: samples.map((s) => s.values.get(name) ?? null),
        })),
    };
};

/**
 * Parses the output of the default RDFM loggers.
 *
 * Every run of a logger produces a block: a header line followed by one
 * value line per second. The client captures all of them at once when the
 * process exits, so they share (almost) the same timestamp. Samples are
 * spread back in time from the end of the block at one second intervals.
 */
const parseLoggersCsv = (records: TelemetryRecord[], source: TimeSource): ParsedTelemetry => {
    const samples: { t: number; values: Map<string, number> }[] = [];
    const names: string[] = [];
    let columns: string[] | null = null;
    let block: { t: number; values: Map<string, number> }[] = [];

    const closeBlock = () => {
        if (block.length == 0) return;
        const end = block[block.length - 1].t;
        block.forEach((s, i) => {
            s.t = end - (block.length - 1 - i) * LOGGERS_SAMPLE_INTERVAL_MS;
            samples.push(s);
        });
        block = [];
    };

    for (const r of records) {
        const line = r.entry.trim();
        if (LOGGERS_HEADER_REGEX.test(line)) {
            closeBlock();
            columns = line.split(',').slice(0, -1);
            for (const c of columns) if (!names.includes(c)) names.push(c);
            continue;
        }
        if (line == '') {
            closeBlock();
            continue;
        }
        // Value lines before the first header can't be attributed to columns
        if (!columns) continue;

        // Values are unquoted, the trailing tags field is quoted
        const fields = line.split(',');
        const values = new Map<string, number>();
        columns.forEach((c, i) => {
            // Non-numeric columns (e.g. `time` from `-t`) are not charted
            if (i < fields.length && isNumber(fields[i])) values.set(c, Number(fields[i]));
        });
        if (values.size > 0) block.push({ t: recordTime(r, source), values });
    }
    closeBlock();

    const numericNames = names.filter((n) => samples.some((s) => s.values.has(n)));
    if (numericNames.length == 0) return NO_SERIES;
    return { format: 'loggers-csv', ...toSeries(samples, numericNames) };
};

const parseNumbers = (records: TelemetryRecord[], source: TimeSource): ParsedTelemetry => {
    const samples = records
        .filter((r) => r.entry.trim() != '')
        .map((r) => ({ t: recordTime(r, source), values: new Map([['value', Number(r.entry)]]) }));
    return { format: 'number', ...toSeries(samples, ['value']) };
};

/** Flattens numeric leaves of a JSON value into `path -> number` */
const flattenNumbers = (value: unknown, path: string, out: Map<string, number>) => {
    if (typeof value == 'number') {
        out.set(path || 'value', value);
    } else if (Array.isArray(value)) {
        value.forEach((v, i) => flattenNumbers(v, `${path}[${i}]`, out));
    } else if (value !== null && typeof value == 'object') {
        for (const [k, v] of Object.entries(value)) {
            flattenNumbers(v, path ? `${path}.${k}` : k, out);
        }
    }
};

const parseJson = (records: TelemetryRecord[], source: TimeSource): ParsedTelemetry => {
    const samples: { t: number; values: Map<string, number> }[] = [];
    const names: string[] = [];
    for (const r of records) {
        let parsed: unknown;
        try {
            parsed = JSON.parse(r.entry);
        } catch {
            continue;
        }
        const values = new Map<string, number>();
        flattenNumbers(parsed, '', values);
        if (values.size == 0) continue;
        for (const n of values.keys()) if (!names.includes(n)) names.push(n);
        samples.push({ t: recordTime(r, source), values });
    }
    if (names.length == 0) return NO_SERIES;
    return { format: 'json', ...toSeries(samples, names) };
};

/**
 * Extracts one number per entry with a regular expression, using its first
 * capture group (or the whole match if there are no groups).
 */
export const parseWithRegex = (
    records: TelemetryRecord[],
    source: TimeSource,
    regex: RegExp,
): ParsedTelemetry => {
    const samples: { t: number; values: Map<string, number> }[] = [];
    for (const r of records) {
        const match = regex.exec(r.entry);
        if (!match) continue;
        const captured = match.length > 1 ? match[1] : match[0];
        if (captured === undefined || !isNumber(captured)) continue;
        samples.push({
            t: recordTime(r, source),
            values: new Map([['match', Number(captured)]]),
        });
    }
    if (samples.length == 0) return NO_SERIES;
    return { format: 'regex', ...toSeries(samples, ['match']) };
};

/** Picks a parser for the records of a single key based on their contents. */
export const parseTelemetry = (records: TelemetryRecord[], source: TimeSource): ParsedTelemetry => {
    const nonEmpty = records.filter((r) => r.entry.trim() != '');
    if (nonEmpty.length == 0) return NO_SERIES;

    if (nonEmpty.some((r) => LOGGERS_HEADER_REGEX.test(r.entry.trim()))) {
        return parseLoggersCsv(records, source);
    }
    if (nonEmpty.every((r) => isNumber(r.entry))) {
        return parseNumbers(nonEmpty, source);
    }
    if (nonEmpty.some((r) => r.entry.trimStart().startsWith('{'))) {
        return parseJson(nonEmpty, source);
    }
    return NO_SERIES;
};

/**
 * Names of series whose values never change (e.g. `number-of-cpus` in a JSON
 * report), unless all of them are constant. These start hidden in the chart.
 */
export const constantSeriesNames = (parsed: ParsedTelemetry): string[] => {
    const constant = parsed.series
        .filter((s) => {
            const present = s.values.filter((v) => v !== null);
            return !present.some((v) => v !== present[0]);
        })
        .map((s) => s.name);
    return constant.length == parsed.series.length ? [] : constant;
};
