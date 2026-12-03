import Layout from "../components/Layout";
import AnimatedHeading from "../components/AnimatedHeading";

export default function Members() {
  const team = [
    { name: "Seetharama", role: "Frontend", img: "/member1.png" },
    { name: "Vaishnavi", role: "UI Design", img: "/member2.png" },
    { name: "Vedashree", role: "Backend", img: "/member3.png" },
    { name: "Yash", role: "AI Model", img: "/member4.png" },
  ];

  return (
    <Layout>

      <div className="page-members page-content mx-auto px-6 py-8">
        
        {/* HEADER */}
        <AnimatedHeading hero as="h1" className="page-heading text-4xl font-bold text-center mb-3">
          Meet Our Team
        </AnimatedHeading>
        <p className="text-center text-[#61756A] mb-16">
          Talented developers building the future of AI traffic control
        </p>

        {/* TEAM GRID */}
        <div className="grid md:grid-cols-4 gap-10">

          {team.map((m, i) => (
            <div
              key={i}
              className="group relative bg-white border border-[#DCE5DF] rounded-2xl p-8 text-center transition duration-200 shadow-sm"
            >
              {/* PROFILE IMAGE */}
              <div className="relative mx-auto w-36 h-36 rounded-full border-4 border-[#27845A] overflow-hidden shadow-sm">
                <img
                  src={m.img}
                  alt={m.name}
                  className="w-full h-full object-cover"
                />
              </div>

              {/* NAME */}
              <h2 className="text-lg font-semibold text-[#172B24] mt-6">
                {m.name}
              </h2>

              {/* ROLE */}
              <p className="text-[#61756A] font-medium">
                {m.role}
              </p>

            </div>
          ))}

        </div>

      </div>

    </Layout>
  );
}