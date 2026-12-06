import DashboardHome from "./dashboard-home";

// The project list is fetched in the browser after sign-in, so this segment
// cannot be validated for instant navigation.
export const instant = false;

export default function DashboardPage() {
  return <DashboardHome />;
}
