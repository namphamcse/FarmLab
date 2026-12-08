import { FarmWorkspace } from "@/components/farm-workspace";

export default function HomePage() {
  return <FarmWorkspace demo={process.env.NEXT_PUBLIC_DEMO_MODE === "true"} />;
}
