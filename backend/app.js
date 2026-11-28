const express = require('express');
const cors = require('cors');
const cookieParser = require('cookie-parser');
const mongoose = require('mongoose');
const { appOrigin, requireBrowserCsrf } = require('./src/utils/browserSession');
const overviewRoutes = require('./src/routes/overview.routes');
const authRoutes = require('./src/routes/auth.routes');
const onboardingRoutes = require('./src/routes/onboarding.routes');
const surveyRoutes = require('./src/routes/survey.routes');
const surveyTemplateRoutes = require('./src/routes/surveyTemplate.routes');
const branchRoutes = require('./src/routes/branch.routes');
const businessRoutes = require('./src/routes/business.routes');
const reportRoutes = require('./src/routes/reports.routes');
const sentimentRoutes = require('./src/routes/overviewSentiment.routes');
const analyticsRoutes = require('./src/routes/overviewAnalytics.routes');
const topicsComplaints = require('./src/routes/topics-complaints.routes');
const trendsRoutes = require('./src/routes/overviewTrends.routes');
const branchComparisonRoutes = require('./src/routes/branchComparison.routes');

const app = express();
if (process.env.TRUST_SINGLE_PROXY === 'true') app.set('trust proxy', 1);

app.use('/api', (_req, res, next) => {
  res.set('Cache-Control', 'no-store');
  next();
});
app.use(
  cors({
    origin: (origin, done) => done(null, origin === appOrigin() ? origin : false),
    credentials: true,
  }),
);
app.use(
  express.json({
    verify: (req, _res, buffer) => {
      if (/^\/api\/ai(?:\/|\?|$)/iu.test(req.originalUrl) && buffer.length > 65536) {
        const error = new Error('AI request too large');
        error.type = 'entity.too.large';
        throw error;
      }
    },
  }),
);
app.use(cookieParser());
app.use('/api', requireBrowserCsrf);
app.get('/api/health/live', (req, res) => res.json({ status: 'ok' }));
app.get('/api/health/ready', async (req, res) => {
  try {
    if (mongoose.connection.readyState !== 1) throw new Error('not connected');
    await mongoose.connection.db.command({ ping: 1 }, { timeoutMS: 3000 });
    res.json({ status: 'ready' });
  } catch {
    res.status(503).json({ status: 'unavailable' });
  }
});

app.get('/', (req, res) => {
  res.json({
    message: 'Customer Feedback API',
  });
});

app.use('/api/branch-comparison', branchComparisonRoutes);
app.use('/api/trends', trendsRoutes);
app.use('/api/analytics', analyticsRoutes);
app.use('/api/topics', topicsComplaints);
app.use('/api/sentiment', sentimentRoutes);
app.use('/api/overview', overviewRoutes);
app.use('/api/auth', authRoutes);
app.use('/api/onboarding', onboardingRoutes);
app.use('/api/surveys', surveyRoutes);
app.use('/api/survey-templates', surveyTemplateRoutes);
app.use('/api/branches', branchRoutes);
app.use('/api/business', businessRoutes);
app.use('/api/reports', reportRoutes);
app.use('/api/feedbacks', require('./src/routes/feedback.routes'));
app.use('/api/ai/assistant', require('./src/routes/assistant.routes'));
app.use('/api/ai', require('./src/routes/ai.routes'));
app.use('/api/settings', require('./src/routes/settings.routes'));
app.use('/api/public', require('./src/routes/publicSurvey.routes'));
app.use((error, req, res, next) => {
  if (res.headersSent) return next(error);
  const status =
    error.type === 'entity.parse.failed' ? 400 : error.type === 'entity.too.large' ? 413 : 500;
  res.status(status).json({
    message: status === 500 ? 'Something went wrong, please try again' : 'Invalid request body',
  });
});

module.exports = app;
