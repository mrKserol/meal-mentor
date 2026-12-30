import { Link } from "react-router-dom";
import { subscriptionOptionUrl } from "../../utils/addons";

export function AdditiveAccess() {
  return <Link className="mm-button mm-soft w-full" state={{canGoBack: true}}
    to={subscriptionOptionUrl("additives")}>Условия доступа к добавкам</Link>;
}
