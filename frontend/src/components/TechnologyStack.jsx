import { BarChart3, Database, FileText, MonitorCog, Settings2, Sparkles } from "lucide-react";
import { motion } from "framer-motion";
import AnimatedHeading from "./AnimatedHeading";

const stacks = [
  {
    icon: MonitorCog,
    title: "Frontend",
    technologies: ["React", "Bootstrap", "Vite"],
  },
  {
    icon: Settings2,
    title: "Backend",
    technologies: ["Python", "Flask"],
  },
  {
    icon: Sparkles,
    title: "AI & Vision",
    technologies: ["YOLOv8", "OpenCV"],
  },
  {
    icon: Database,
    title: "Database",
    technologies: ["MongoDB Atlas"],
  },
  {
    icon: BarChart3,
    title: "Analytics",
    technologies: ["Recharts"],
  },
  {
    icon: FileText,
    title: "Reports",
    technologies: ["PDF Export", "CSV Export"],
  },
];

export default function TechnologyStack() {
  return (
    <section className="mt-8 lg:mt-10">
      <div className="text-center">
        <AnimatedHeading as="h2" animateOnView={false} className="page-heading text-2xl font-semibold sm:text-3xl">
          Technology Stack
        </AnimatedHeading>
        <p className="mx-auto mt-2 max-w-2xl text-sm leading-6 text-[#61756A] sm:text-base">
          Technologies used in the project, grouped by their role.
        </p>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {stacks.map((stack) => {
          const StackIcon = stack.icon;
          return (
            <motion.div
              key={stack.title}
              className="rounded-2xl border border-[#DCE5DF] bg-white p-4 shadow-sm transition duration-200 hover:border-[#27845A]"
              whileHover={{ y: -2 }}
            >
              <div className="flex items-center gap-2">
                {StackIcon ? <StackIcon className="h-5 w-5 text-[#27845A]" strokeWidth={2.1} /> : null}
                <h3 className="text-base font-semibold text-[#173B2E]">{stack.title}</h3>
              </div>

            <div className="mt-3 flex flex-wrap gap-2">
              {stack.technologies.map((tech) => (
                <span key={tech} className="rounded-full border border-[#DCE5DF] bg-[#E8F2EC] px-2.5 py-1 text-[11px] font-medium text-[#173B2E]">
                  {tech}
                </span>
              ))}
            </div>
          </motion.div>
          );
        })}
      </div>
    </section>
  );
}
