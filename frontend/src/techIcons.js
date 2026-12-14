// Official technology logos from Devicon (MIT licence). Only the logos named here go into the build.
const files = import.meta.glob(
  '/node_modules/devicon/icons/{python,typescript,javascript,java,kotlin,cplusplus,c,csharp,go,rust,swift,php,ruby,dart,html5,css3,jupyter,arduino,matlab,react,nextjs,nuxtjs,vuejs,angular,svelte,vitejs,tailwindcss,bootstrap,jquery,redux,streamlit,flutter,express,nodejs,django,flask,fastapi,spring,nestjs,laravel,socketio,rails,numpy,pandas,scikitlearn,tensorflow,pytorch,keras,opencv,matplotlib,sqlalchemy,postgresql,mongodb,mysql,sqlite,redis,prisma,firebase,supabase,sequelize,hibernate,amazonwebservices,docker,vercel,githubactions,gitlab,jenkins,netlify,heroku,nginx,jest,mocha,junit,cypressio,playwright,selenium,vitest,pytest}/*-{original,plain}.svg',
  { eager: true, query: '?url', import: 'default' },
)
const bySlug = {}
for (const [path, url] of Object.entries(files)) {
  const [, slug, kind] = path.match(/icons\/([^/]+)\/[^/]+-(original|plain)\.svg$/)
  if (kind === 'original' || !bySlug[slug]) bySlug[slug] = url
}
const SLUG = {
  'c++': 'cplusplus', 'c#': 'csharp', html: 'html5', css: 'css3', 'jupyter notebook': 'jupyter', 'react native': 'react',
  'next.js': 'nextjs', nuxt: 'nuxtjs', vue: 'vuejs', vite: 'vitejs', 'tailwind css': 'tailwindcss', 'node.js': 'nodejs',
  'spring boot': 'spring', 'socket.io': 'socketio', 'scikit-learn': 'scikitlearn', aws: 'amazonwebservices',
  'docker compose': 'docker', 'github actions': 'githubactions', 'gitlab ci': 'gitlab', cypress: 'cypressio',
  'heroku-style deploy': 'heroku',
}
export function techIcon(name) {
  const key = name.toLowerCase()
  return bySlug[SLUG[key] || key.replace(/[^a-z0-9]/g, '')] || null
}
