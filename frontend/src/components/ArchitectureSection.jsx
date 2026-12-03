import { ArrowDown, ArrowRight, BarChart3, Camera, Database, FileText, Gauge, MonitorCog, Route, Upload, Waypoints } from "lucide-react";
import AnimatedHeading from "./AnimatedHeading";

const steps = [
  {
    icon: Upload,
    title: "Video Input",
    description: "Footage enters the processing pipeline.",
    accent: "bg-green-50",
  },
  {
    icon: Camera,
    title: "YOLO Detection",
    description: "Vehicles are detected frame by frame.",
    accent: "bg-green-50",
  },
  {
    icon: Waypoints,
    title: "Vehicle Counting",
    description: "Detected vehicles are counted for each road.",
    accent: "bg-green-50",
  },
  {
    icon: Gauge,
    title: "Traffic Density Analysis",
    description: "The system evaluates congestion levels.",
    accent: "bg-green-50",
  },
  {
    icon: Route,
    title: "Adaptive Signal Optimization",
    description: "Signal timing is adjusted dynamically.",
    accent: "bg-green-50",
  },
  {
    icon: MonitorCog,
    title: "Live Dashboard",
    description: "Current traffic status is displayed instantly.",
    accent: "bg-green-50",
  },
  {
    icon: Database,
    title: "MongoDB Storage",
    description: "Results are persisted for later use.",
    accent: "bg-green-50",
  },
  {
    icon: BarChart3,
    title: "Historical Analytics",
    description: "Past traffic patterns are analyzed over time.",
    accent: "bg-green-50",
  },
  {
    icon: FileText,
    title: "Report Generation",
    description: "Reports are exported for review and sharing.",
    accent: "bg-green-50",
  },
];

export default function ArchitectureSection() {
  return (
    <section className="mt-8 lg:mt-10">
      <div className="text-center">
        <AnimatedHeading as="h2" animateOnView={false} className="page-heading text-2xl font-semibold sm:text-3xl">
          System Architecture & Workflow
        </AnimatedHeading>
      </div>

      <div className="mt-6">
        <div className="flex flex-wrap items-start justify-center gap-3 md:gap-4 lg:gap-3">
          {steps.map((step, index) => (
            <div key={step.title} className="flex w-full flex-col items-center md:w-[calc(50%-0.75rem)] lg:w-auto lg:flex-1">
              <div className="flow-card">
                <div className={`inline-flex rounded-xl ${step.accent} p-3`}>
                  {step.icon ? <step.icon className="h-6 w-6 text-[#27845A]" strokeWidth={2.2} /> : null}
                </div>
                <h3 className="mt-3 text-base font-semibold text-[#173B2E]">{step.title}</h3>
                <p className="mt-2 text-sm leading-6 text-[#61756A]">{step.description}</p>
              </div>

              {index < steps.length - 1 && (
                <>
                  <div className="flow-connector hidden lg:flex">
                    <div className="flow-connector-line" />
                    <ArrowRight className="flow-connector-icon" aria-hidden="true" />
                  </div>
                  <div className="flow-connector flex flex-col items-center lg:hidden">
                    <div className="flow-connector-line vertical" />
                    <ArrowDown className="flow-connector-icon" aria-hidden="true" />
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
