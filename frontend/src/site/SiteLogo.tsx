import { Link } from "react-router-dom";
import { LogoMark } from "../components/LogoMark";

/** Знак и название на обложке и в Docs (цвета сайта, не темы сервиса). */
export function SiteLogo({ suffix }: { suffix?: string }) {
  return (
    <Link to="/" className="site-brand" aria-label="AutoFlow — на главную">
      <LogoMark size={32} />
      <span>AutoFlow</span>
      {suffix && <span className="site-brand-suffix">{suffix}</span>}
    </Link>
  );
}

/** Кнопка входа или «Открыть AutoFlow»: обычный переход страницы — приложение грузится сразу, без промежуточного экрана. */
export function EnterButton({ signedIn, small }: { signedIn: boolean; small?: boolean }) {
  return (
    <a
      href={signedIn ? "/automations" : "/login"}
      className={`site-btn site-btn--primary${small ? " site-btn--sm" : ""}`}
    >
      {signedIn ? "Открыть AutoFlow" : "Войти через Telegram →"}
    </a>
  );
}
