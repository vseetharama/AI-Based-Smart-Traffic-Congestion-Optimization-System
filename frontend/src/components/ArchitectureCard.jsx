export default function ArchitectureCard({ icon, title, description, accent }) {
  return (
    <div className="group h-full rounded-2xl border border-[#DCE5DF] bg-white p-4 shadow-sm transition duration-200 hover:border-[#27845A]">
      <div className={`inline-flex rounded-xl ${accent} p-2.5 text-xl text-[#27845A]`}>{icon}</div>
      <h3 className="mt-3 text-base font-semibold text-[#173B2E]">{title}</h3>
      <p className="mt-2 text-sm leading-6 text-[#61756A]">{description}</p>
    </div>
  );
}
