import { ArrowDown, ArrowRight, BarChart3, Camera, Database, Gauge, MonitorCog, Route, Upload, Waypoints } from "lucide-react";
import WorkflowStep from "./WorkflowStep";

const steps = [
  {
    stepNumber: "01",
    icon: Upload,
    title: "Upload Traffic Video",
    description: "Users upload video footage for one or more roads.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "02",
    icon: Camera,
    title: "YOLOv8 Vehicle Detection",
    description: "Vehicles are detected in every video frame.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "03",
    icon: Waypoints,
    title: "Vehicle Counting",
    description: "Detected vehicles are counted for each road.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "04",
    icon: Gauge,
    title: "Traffic Density Analysis",
    description: "Traffic is classified as LOW, MEDIUM, or HIGH.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "05",
    icon: Route,
    title: "Adaptive Signal Optimization",
    description: "Signal timings are adjusted based on congestion.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "06",
    icon: MonitorCog,
    title: "Live Dashboard Update",
    description: "Road status, density, and timers are shown in real time.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "07",
    icon: Database,
    title: "Historical Data Storage",
    description: "Traffic insights are stored in MongoDB Atlas.",
    accent: "bg-green-50",
  },
  {
    stepNumber: "08",
    icon: BarChart3,
    title: "Analytics & Report Generation",
    description: "Charts, PDF reports, and CSV exports are generated.",
    accent: "bg-green-50",
  },
];

export default function WorkflowTimeline() {
  return (
    <section className="mt-10 md:mt-14">
      <div className="text-center">
        <h2 className="page-heading text-2xl font-semibold sm:text-3xl">
          Workflow
        </h2>
        <p className="mx-auto mt-2 max-w-2xl text-sm leading-6 text-[#61756A] sm:text-base">
          Operational lifecycle of the AI-powered traffic management system.
        </p>
      </div>

      <div className="mt-6">
        <div className="hidden lg:block">
          <div className="flex items-start justify-between gap-3">
            {steps.map((step, index) => (
              <div key={step.title} className="flex-1">
                <WorkflowStep {...step} />
                {index < steps.length - 1 && (
                  <div className="mt-3 flex justify-center">
                    <ArrowRight className="h-8 w-8 rounded-full border border-[#D6E8DC] bg-[#E8F2EC] p-2 text-[#27845A]" aria-hidden="true" />
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>

        <div className="block lg:hidden">
          <div className="mx-auto max-w-2xl space-y-4">
            {steps.map((step, index) => (
              <div key={step.title} className="relative">
                <WorkflowStep {...step} />
                {index < steps.length - 1 && (
                  <div className="flex justify-center py-2">
                    <ArrowDown className="h-6 w-6 rounded-full border border-[#D6E8DC] bg-[#E8F2EC] p-1 text-[#27845A]" aria-hidden="true" />
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
