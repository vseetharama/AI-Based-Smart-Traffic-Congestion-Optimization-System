import { useState } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import { BarChart3, CarFront, Database, FileText, Gauge, Route, Upload } from "lucide-react";
import Layout from "../components/Layout";
import OverviewSection from "../components/OverviewSection";
import TechnologyStack from "../components/TechnologyStack";
import ArchitectureSection from "../components/ArchitectureSection";
import FeatureCard from "../components/FeatureCard";
import ModalFeature from "../components/ModalFeature";
import AnimatedHeading from "../components/AnimatedHeading";

export default function Home() {
  const [activeFeature, setActiveFeature] = useState(null);
  const prefersReducedMotion = useReducedMotion();

  const features = [
    {
      icon: CarFront,
      title: "Live Junction Monitoring",
      tagline: "Four-road status at a glance",
      description: "Review each road’s signal state, vehicle count, traffic density, and timer on the dashboard.",
      details: "The dashboard presents the current information available for all four monitored roads.",
      accent: "bg-green-50",
    },
    {
      icon: Upload,
      title: "Road Video Upload",
      tagline: "Submit footage for analysis",
      description: "Select video files for one or more roads and submit them through the upload page.",
      details: "The upload page supports video selection for each of the four roads and reports processing status.",
      accent: "bg-green-50",
    },
    {
      icon: Route,
      title: "Signal Status",
      tagline: "Clear state for each road",
      description: "See the current signal state and timer for every monitored road.",
      details: "The dashboard displays each road’s current signal state and countdown.",
      accent: "bg-green-50",
    },
    {
      icon: Gauge,
      title: "Traffic Analytics",
      tagline: "Live and historical views",
      description: "Review traffic summaries and charts from available records.",
      details: "Analytics presents traffic summaries and charts for the selected available period.",
      accent: "bg-green-50",
    },
    {
      icon: Database,
      title: "Historical Records",
      tagline: "Review stored traffic information",
      description: "Explore historical traffic information when records are available.",
      details: "The analytics page provides historical views for available traffic records.",
      accent: "bg-green-50",
    },
    {
      icon: FileText,
      title: "Report Export",
      tagline: "Download historical summaries",
      description: "Export available historical analytics as PDF or CSV for reporting and review.",
      details: "PDF and CSV exports are available from the historical analytics views.",
      accent: "bg-green-50",
    },
  ];

  return (
    <Layout>
      <div className="page-home w-full max-w-full">

      {/* HERO */}
      <motion.section
        className="py-3 text-center"
        initial={prefersReducedMotion ? false : { opacity: 0, y: 24 }}
        animate={prefersReducedMotion ? undefined : { opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: "easeOut" }}
      >
        <div className="mx-auto max-w-4xl">
          <AnimatedHeading hero className="page-heading text-4xl font-bold sm:text-5xl lg:text-6xl">
            AI-Based Smart Traffic Congestion Optimization System
          </AnimatedHeading>
          <motion.p
            className="mx-auto mt-4 max-w-2xl text-base text-[#61756A] sm:text-lg"
            initial={prefersReducedMotion ? false : { opacity: 0, y: 16 }}
            animate={prefersReducedMotion ? undefined : { opacity: 1, y: 0 }}
            transition={{ delay: 0.24, duration: 0.45 }}
          >
            A unified view of road conditions, signal status, and available traffic records.
          </motion.p>
        </div>

        <motion.div
          className="mt-6 flex flex-wrap justify-center gap-3"
          initial={prefersReducedMotion ? false : { opacity: 0, y: 14 }}
          animate={prefersReducedMotion ? undefined : { opacity: 1, y: 0 }}
          transition={{ delay: 0.34, duration: 0.45 }}
        >
          <motion.div whileHover={prefersReducedMotion ? undefined : { scale: 1.02 }} whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}>
            <Link to="/dashboard" className="btn btn-primary rounded-pill px-4 py-2 inline-flex items-center gap-2">
              <Route className="h-4 w-4" strokeWidth={2.2} />
              <span>Live Dashboard</span>
            </Link>
          </motion.div>
          <motion.div whileHover={prefersReducedMotion ? undefined : { scale: 1.02 }} whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}>
            <Link to="/analytics" className="btn btn-outline-light rounded-pill px-4 py-2 inline-flex items-center gap-2">
              <BarChart3 className="h-4 w-4" strokeWidth={2.2} />
              <span>Analytics</span>
            </Link>
          </motion.div>
          <motion.div whileHover={prefersReducedMotion ? undefined : { scale: 1.02 }} whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}>
            <Link to="/upload" className="btn btn-outline-light rounded-pill px-4 py-2 inline-flex items-center gap-2">
              <Upload className="h-4 w-4" strokeWidth={2.2} />
              <span>Upload Videos</span>
            </Link>
          </motion.div>
          <motion.div whileHover={prefersReducedMotion ? undefined : { scale: 1.02 }} whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}>
            <a href="https://github.com/vseetharama/AI-Traffic-Control-System" target="_blank" rel="noreferrer" className="btn btn-outline-secondary rounded-pill px-4 py-2">
              GitHub
            </a>
          </motion.div>
        </motion.div>
      </motion.section>

      <OverviewSection />
      <TechnologyStack />
      <ArchitectureSection />

      {/* FEATURES */}
      <section className="mt-8 lg:mt-10">
        <div className="text-center">
          <AnimatedHeading animateOnView={false} className="page-heading text-2xl font-semibold sm:text-3xl">
            Core Features
          </AnimatedHeading>
          <p className="mx-auto mt-2 max-w-2xl text-sm leading-6 text-[#61756A] sm:text-base">
            Tools for submitting road footage, monitoring the junction, and reviewing traffic information.
          </p>
        </div>

        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {features.map((feature) => (
            <motion.div
              key={feature.title}
              className="h-full"
            >
              <FeatureCard {...feature} onLearnMore={() => setActiveFeature(feature)} />
            </motion.div>
          ))}
        </div>
      </section>

      <section
        className="mt-8 rounded-2xl border border-[#DCE5DF] bg-white px-5 py-6 shadow-sm sm:px-8"
      >
        <div className="row align-items-center g-4">
          <div className="col-12 col-lg-8">
            <h3 className="text-xl font-semibold text-[#173B2E]">Project Team</h3>
            <p className="mt-2 text-sm leading-6 text-[#61756A]">
              Meet the contributors behind this traffic management project.
            </p>
          </div>
          <div className="col-12 col-lg-4 text-lg-end">
            <motion.div whileHover={prefersReducedMotion ? undefined : { scale: 1.02 }} whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}>
              <Link to="/members" className="btn btn-outline-light rounded-pill px-4 py-2">
                Meet the Team
              </Link>
            </motion.div>
          </div>
        </div>
      </section>

      <footer
        className="mt-6 rounded-2xl border border-[#DCE5DF] bg-white px-5 py-5 text-sm text-[#61756A] shadow-sm sm:px-8"
      >
        <div className="row g-4">
          <div className="col-12 col-lg-4">
            <p className="mb-0">Team 05 · Computer Science & Engineering</p>
          </div>
          <div className="col-12 col-lg-8 text-sm-start text-lg-end">
            <p className="mb-0">© 2026</p>
          </div>
        </div>
      </footer>

      <ModalFeature isOpen={Boolean(activeFeature)} onClose={() => setActiveFeature(null)} feature={activeFeature} />

      </div>
    </Layout>
  );
}