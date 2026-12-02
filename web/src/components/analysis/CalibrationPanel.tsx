import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { Report } from "../../api/client";
import { type CalibrationInput, useCalibration, useSaveCalibration } from "../../api/queries";
import { errorText } from "../../errors";
import { input, label, primary, subtle } from "../ui";
import type { Point } from "./calibration";
import { formatNumber } from "./format";

/** The athlete runs mid-lane, half a 1.22 m lane beyond the cone line (the API's default). */
const HALF_LANE_M = 0.61;


interface Props {
  sessionId: number;
  report: Report;
  /** Points clicked on the video, owned by the page (the player draws them). */
  points: Point[] | null;
  onPoints: (points: Point[] | null) => void;
}


/** Pixel → metre scale of the session: cones clicked on the video (ADR 0015). */
export function CalibrationPanel({ sessionId, report, points, onPoints }: Props) {
  const { t, i18n } = useTranslation();
  const saved = useCalibration(sessionId);
  const save = useSaveCalibration(sessionId);
  const [camera, setCamera] = useState("");
  const scale = report.scale;
  const editing = points !== null;

  const start = () => {
    const cones = saved.data?.cones ?? [];
    onPoints(cones.map((c) => ({ x: c.x, y: c.y, distance: String(c.distance_m) })));
    setCamera(saved.data?.camera_to_cones_m == null ? "" : String(saved.data.camera_to_cones_m));
  };

  const distances = (points ?? []).map((p) => Number(p.distance.replace(",", ".")));
  const valid =
    (points ?? []).length >= 2 &&
    (points ?? []).every((p) => p.distance.trim() !== "") &&
    distances.every((d) => Number.isFinite(d) && d >= 0) &&
    new Set(distances).size === distances.length;
  const cameraM = Number(camera.replace(",", "."));
  const cameraOk = camera.trim() === "" || (Number.isFinite(cameraM) && cameraM > 0);
  const ready = valid && cameraOk;

  const submit = () => {
    if (!points || !ready) return;
    const body: CalibrationInput = {
      cones: points.map((p, i) => ({ x: p.x, y: p.y, distance_m: distances[i] ?? 0 })),
      camera_to_cones_m: camera.trim() === "" ? null : cameraM,
      athlete_offset_m: saved.data?.athlete_offset_m ?? HALF_LANE_M,
    };
    save.mutate(body, {
      onSuccess: () => {
        onPoints(null);
      },
    });
  };

  return (
    <section aria-labelledby="calibration-title" className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="calibration-title" className="font-medium">
          {t("calibration.title")}
        </h2>
        <span className="text-stone-600 dark:text-stone-400">
          {scale
            ? t(`calibration.method.${scale.method}`, {
                pct: formatNumber(scale.rel_uncertainty * 100, 0, i18n.language),
              })
            : t("calibration.none")}
        </span>
        {!editing && (
          <button type="button" className={subtle + " ml-auto"} onClick={start}>
            {saved.data ? t("calibration.edit") : t("calibration.start")}
          </button>
        )}
      </div>
      {editing && (
        <div className="space-y-3 rounded-lg border border-amber-300 p-3 dark:border-amber-800">
          <p className="text-stone-600 dark:text-stone-400">{t("calibration.howTo")}</p>
          {points.length === 0 ? (
            <p className="text-amber-700 dark:text-amber-400">{t("calibration.clickFirst")}</p>
          ) : (
            <ol className="space-y-1">
              {points.map((p, i) => (
                <li key={i} className="flex items-center gap-2">
                  <span className="w-6 text-stone-500">{i + 1}.</span>
                  <label className="flex items-center gap-1">
                    <span className="sr-only">{t("calibration.distanceOf", { n: i + 1 })}</span>
                    <input
                      inputMode="decimal"
                      value={p.distance}
                      onChange={(e) => {
                        onPoints(points.map((q, j) => (j === i ? { ...q, distance: e.target.value } : q)));
                      }}
                      className={input + " w-20"}
                    />
                    m
                  </label>
                  <button
                    type="button"
                    className="text-xs text-stone-500 underline"
                    onClick={() => {
                      onPoints(points.filter((_, j) => j !== i));
                    }}
                  >
                    {t("calibration.remove")}
                  </button>
                </li>
              ))}
            </ol>
          )}
          <label className={label}>
            {t("calibration.camera")}
            <input
              inputMode="decimal"
              value={camera}
              onChange={(e) => {
                setCamera(e.target.value);
              }}
              placeholder={t("calibration.cameraPlaceholder")}
              className={input + " mt-1 w-40"}
            />
          </label>
          {!cameraOk && (
            <p className="text-amber-700 dark:text-amber-400">{t("calibration.badCamera")}</p>
          )}
          {points.length >= 2 && !valid && (
            <p className="text-amber-700 dark:text-amber-400">{t("calibration.invalid")}</p>
          )}
          {save.isError && (
            <p role="alert" className="text-track-700 dark:text-track-500">
              {errorText(save.error, t)}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className={primary} disabled={!ready || save.isPending} onClick={submit}>
              {t("calibration.save")}
            </button>
            <button
              type="button"
              className={subtle}
              onClick={() => {
                onPoints(null);
              }}
            >
              {t("calibration.cancel")}
            </button>
            {saved.data && (
              <button
                type="button"
                className={subtle + " ml-auto"}
                disabled={save.isPending}
                onClick={() => {
                  save.mutate(null, {
                    onSuccess: () => {
                      onPoints(null);
                    },
                  });
                }}
              >
                {t("calibration.clear")}
              </button>
            )}
          </div>
          <p className="text-xs text-stone-500 dark:text-stone-400">{t("calibration.reanalysis")}</p>
        </div>
      )}
    </section>
  );
}
