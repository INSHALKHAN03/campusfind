/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

const flaskRoutes = [
  { route: '/', page: 'Homepage', template: 'templates/index.html', access: 'Public' },
  { route: '/register', page: 'Student Registration', template: 'templates/register.html', access: 'Public' },
  { route: '/login', page: 'Student Login', template: 'templates/login.html', access: 'Public' },
  { route: '/dashboard', page: 'Student Dashboard', template: 'templates/dashboard.html', access: 'Student / Admin' },
  { route: '/report/lost', page: 'Report Lost Item', template: 'templates/report_lost.html', access: 'Authenticated' },
  { route: '/report/found', page: 'Report Found Item', template: 'templates/report_found.html', access: 'Authenticated' },
  { route: '/search', page: 'Search Lost & Found', template: 'templates/search.html', access: 'Public' },
  { route: '/my-reports', page: 'My Reports + AI Match', template: 'templates/my_reports.html', access: 'Authenticated' },
  { route: '/claims', page: 'Claim Management', template: 'templates/claims.html', access: 'Authenticated' },
  { route: '/admin', page: 'Admin Dashboard', template: 'templates/admin_dashboard.html', access: 'Admin Only' },
];

export default function App() {
  return (
    <div className="min-h-screen bg-[#F4F6F9] text-[#0F172A] flex flex-col">
      <header className="bg-[#0F2447] text-white border-b border-white/10">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between gap-6">
          <div className="text-lg font-bold tracking-tight whitespace-nowrap">CampusFind</div>
          <div className="text-sm text-blue-200 whitespace-nowrap">
            Python Flask + SQLite + Bootstrap 5 + Gemini API
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto w-full px-6 py-10 flex-1 space-y-8">
        <section className="bg-white border border-[#DDE3EC] rounded-xl p-6 md:p-8">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#1D4ED8] mb-2">
            Deliverable Ready for Windows Execution
          </p>
          <h1 className="text-2xl md:text-3xl font-bold text-[#0F2447] mb-3">
            Campus Lost &amp; Found Management System (Python Flask)
          </h1>
          <p className="text-sm text-[#475569] max-w-3xl leading-relaxed">
            The complete Python Flask application, SQLite database layer, Google Gemini AI smart matching service,
            Jinja2 Bootstrap 5 templates, and static CSS/JavaScript assets have been generated in the project root.
            Because this preview sandbox runs Node.js without Python pip/Flask installed, download or export the workspace
            and run the commands below on Windows to start the Flask server.
          </p>

          <div className="mt-6 bg-[#0F2447] text-slate-100 rounded-lg p-4 font-mono text-xs md:text-sm overflow-x-auto">
            <div>python -m venv venv</div>
            <div>venv\Scripts\activate</div>
            <div>pip install -r requirements.txt</div>
            <div>copy .env.example .env  &nbsp;# Set GEMINI_API_KEY</div>
            <div className="text-blue-300 font-semibold mt-1">python app.py</div>
          </div>
        </section>

        <section className="bg-white border border-[#DDE3EC] rounded-xl p-6">
          <h2 className="text-lg font-bold text-[#0F2447] mb-4">Implemented Flask Pages &amp; Routes</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#DDE3EC] text-[#0F2447]">
                  <th className="py-2.5 pr-4 font-semibold">Page</th>
                  <th className="py-2.5 pr-4 font-semibold">Flask Route</th>
                  <th className="py-2.5 pr-4 font-semibold">Jinja2 Template</th>
                  <th className="py-2.5 font-semibold">Access Control</th>
                </tr>
              </thead>
              <tbody>
                {flaskRoutes.map((row) => (
                  <tr key={row.route} className="border-b border-[#DDE3EC]/70 last:border-b-0">
                    <td className="py-2.5 pr-4 font-medium">{row.page}</td>
                    <td className="py-2.5 pr-4 font-mono text-xs text-[#1D4ED8]">{row.route}</td>
                    <td className="py-2.5 pr-4 font-mono text-xs text-[#475569]">{row.template}</td>
                    <td className="py-2.5 text-xs text-[#475569]">{row.access}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}
