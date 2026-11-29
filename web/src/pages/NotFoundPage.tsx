import { Link } from "react-router";
import { useTranslation } from "react-i18next";

export function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <section className="py-16 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">{t("notFound.title")}</h1>
      <Link to="/" className="mt-4 inline-block text-track-700 underline dark:text-track-500">
        {t("notFound.back")}
      </Link>
    </section>
  );
}
