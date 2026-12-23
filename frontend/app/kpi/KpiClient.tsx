"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, fetchJourneyMetrics, type JourneyMetrics } from "@/lib/api";

const STEP_LABELS: Record<JourneyMetrics["steps"][number]["step"], string> = {
  search: "Searched",
  view_results: "Saw results",
  select: "Selected an offer",
  init: "Entered details",
  confirm: "Booking confirmed",
};

function targetText(met: boolean | null): string {
  if (met === null) return "Not enough data yet";
  return met ? "✓ Target met" : "✗ Below target";
}

export default function KpiClient() {
  const [metrics, setMetrics] = useState<JourneyMetrics | null>(null);
  const [error, setError] = useState<{ message: string; signIn: boolean } | null>(null);

  useEffect(() => {
    fetchJourneyMetrics()
      .then(setMetrics)
      .catch((requestError: unknown) => setError({
        message: requestError instanceof ApiError ? requestError.message : "The KPIs could not be loaded.",
        signIn: requestError instanceof ApiError && requestError.status === 401,
      }));
  }, []);

  return (
    <div className="kpi-shell">
      <h1>Project KPIs</h1>
      {error && (
        <p role="alert">
          {error.signIn ? <Link href="/auth/signin?returnTo=%2Fkpi">Sign in to see the KPIs</Link> : error.message}
        </p>
      )}
      {!error && !metrics && <p role="status">Loading…</p>}
      {metrics && (
        <>
          <p className="kpi-note">Last {metrics.days} days</p>
          <div className="kpi-grid">
            <section className="kpi-card" aria-labelledby="kpi-completion">
              <h2 id="kpi-completion">Journey completion</h2>
              <p className="kpi-value">
                {metrics.completion_rate_percent === null ? "—" : `${metrics.completion_rate_percent}%`}
              </p>
              <p>{targetText(metrics.target_met)} (above {metrics.target_percent}%)</p>
              <p className="kpi-note">
                {metrics.journeys_completed} of {metrics.journeys_finished} finished journeys ended in a confirmed
                booking. {metrics.journeys_in_progress} still in progress.
              </p>
            </section>
            <section className="kpi-card" aria-labelledby="kpi-speed">
              <h2 id="kpi-speed">Search time, 95th percentile</h2>
              <p className="kpi-value">
                {metrics.search.p95_ms === null ? "—" : `${(metrics.search.p95_ms / 1000).toFixed(2)} s`}
              </p>
              <p>
                {targetText(metrics.search.p95_ms === null ? null : metrics.search.p95_ms < metrics.search.target_ms)}
                {" "}(under {metrics.search.target_ms / 1000} s)
              </p>
              <p className="kpi-note">
                {metrics.search.searches} searches, {metrics.search.from_cache} answered from the cache
                {" "}and {metrics.search.failed} failed.
              </p>
            </section>
          </div>
          <section className="kpi-card" aria-labelledby="kpi-funnel">
            <h2 id="kpi-funnel">Where journeys stop</h2>
            <ol className="kpi-funnel">
              {metrics.steps.map(({ step, journeys, percent }) => (
                <li key={step}>
                  <span>{STEP_LABELS[step]}</span>
                  <span className="kpi-track" aria-hidden="true">
                    <span className="kpi-bar" style={{ width: `${percent ?? 0}%` }} />
                  </span>
                  <span>{journeys}{percent === null ? "" : ` (${percent}%)`}</span>
                </li>
              ))}
            </ol>
            <p className="kpi-note">
              A journey is one visit that searched. It counts as finished when a booking is confirmed or after
              {" "}{metrics.idle_minutes} minutes without activity.
            </p>
          </section>
        </>
      )}
    </div>
  );
}
