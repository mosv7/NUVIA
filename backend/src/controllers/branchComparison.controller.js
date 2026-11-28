const accepted = require('../services/acceptedAnalysis');
const CustomerResponse = require('../models/customerResponse.model');
const Branch = require('../models/branch.model');
const mongoose = require('mongoose');

exports.getBranchComparison = async (req, res) => {
  try {
    const { businessId } = req.user;
    const { branchIds, surveyId, startDate, endDate, lang } = req.query;

    const matchStage = { businessId: new mongoose.Types.ObjectId(businessId) };

    if (branchIds && branchIds !== 'all') {
      const idsArray = branchIds.split(',').map((id) => new mongoose.Types.ObjectId(id.trim()));
      matchStage.branchId = { $in: idsArray };
    }

    if (surveyId) {
      matchStage.surveyId = new mongoose.Types.ObjectId(surveyId);
    }
    if (startDate || endDate) {
      matchStage.submittedAt = {};
      if (startDate) matchStage.submittedAt.$gte = new Date(startDate);
      if (endDate) {
        const endDateTime = new Date(endDate);
        endDateTime.setUTCHours(23, 59, 59, 999);
        matchStage.submittedAt.$lte = endDateTime;
      }
    }
    if (lang && lang !== 'all') {
      matchStage.$or = [{ language: lang }, { declaredLanguage: lang }];
    }

    const aspectAnalysisPipeline = [
      { $match: { ...matchStage, ...accepted } },
      { $unwind: '$analysis.aspects' },
      {
        $group: {
          _id: {
            branchId: '$branchId',
            aspectName: '$analysis.aspects.name',
          },
          avgScore: { $avg: '$analysis.aspects.score' },
          totalMentions: { $sum: 1 },
          positiveCount: {
            $sum: {
              $cond: [{ $eq: ['$analysis.aspects.polarity', 'positive'] }, 1, 0],
            },
          },
          negativeCount: {
            $sum: {
              $cond: [{ $eq: ['$analysis.aspects.polarity', 'negative'] }, 1, 0],
            },
          },
        },
      },
      {
        $project: {
          branchId: '$_id.branchId',
          aspectName: '$_id.aspectName',
          score: { $round: ['$avgScore', 1] },
          totalMentions: 1,
          positiveCount: 1,
          negativeCount: 1,
          positivePercentage: {
            $cond: [
              { $gt: ['$totalMentions', 0] },
              {
                $round: [
                  {
                    $multiply: [{ $divide: ['$positiveCount', '$totalMentions'] }, 100],
                  },
                  1,
                ],
              },
              0,
            ],
          },
        },
      },
      { $sort: { aspectName: 1 } },
    ];

    const [aspectRows, responseCounts, branches] = await Promise.all([
      CustomerResponse.aggregate(aspectAnalysisPipeline),
      CustomerResponse.aggregate([
        { $match: matchStage },
        { $group: { _id: '$branchId', count: { $sum: 1 } } },
      ]),
      Branch.find({
        businessId: matchStage.businessId,
        ...(matchStage.branchId && { _id: matchStage.branchId }),
      })
        .select('name')
        .lean(),
    ]);
    const counts = new Map(responseCounts.map(({ _id, count }) => [String(_id), count]));
    const totalResponses = responseCounts.reduce((sum, row) => sum + row.count, 0);
    const stats = new Map(
      branches.map((branch) => [
        String(branch._id),
        { branch, positives: 0, mentions: 0, best: null },
      ]),
    );
    const aspectScoresByBranch = [];
    let totalPositives = 0,
      totalMentions = 0;
    for (const row of aspectRows) {
      const stat = stats.get(String(row.branchId));
      if (!stat) continue;
      aspectScoresByBranch.push({ ...row, branchName: stat.branch.name });
      stat.positives += row.positiveCount;
      stat.mentions += row.totalMentions;
      totalPositives += row.positiveCount;
      totalMentions += row.totalMentions;
      if (Number.isFinite(row.score) && (!stat.best || row.score > stat.best.score))
        stat.best = row;
    }
    aspectScoresByBranch.sort((a, b) => a.branchName.localeCompare(b.branchName));
    const percentage = (positive, total) =>
      total ? Number(((100 * positive) / total).toFixed(1)) : null;
    const overallPositiveSentiment = percentage(totalPositives, totalMentions);
    const branchesOverview = [];
    const notableDifferences = [];
    for (const [id, { branch, positives, mentions, best }] of stats) {
      branchesOverview.push({
        branchId: branch._id,
        branchName: branch.name,
        positivePercentage: percentage(positives, mentions),
        totalReviews: counts.get(id) || 0,
        status: mentions ? 'Available' : 'Insufficient data',
      });
      if (best)
        notableDifferences.push({
          title: `${branch.name} has its highest average in ${best.aspectName}`,
          description: `${branch.name} achieves its highest score in ${best.aspectName} with ${best.score}.`,
        });
    }
    branchesOverview.sort((a, b) => (b.positivePercentage ?? -1) - (a.positivePercentage ?? -1));
    const activeBranches = branchesOverview.filter((b) => b.totalReviews > 0);
    const scoredBranches = activeBranches.filter((b) => b.positivePercentage !== null);
    const sentimentGap =
      scoredBranches.length >= 2
        ? Number(
            (
              scoredBranches[0].positivePercentage - scoredBranches.at(-1).positivePercentage
            ).toFixed(1),
          )
        : null;

    // If there is not enough data to generate specific insights, we provide a general message
    if (notableDifferences.length === 0 && activeBranches.length > 0) {
      notableDifferences.push({
        title: 'Performance Overview',
        description: 'Awaiting more aspect evaluations to display specific branch highlights.',
      });
    }

    res.status(200).json({
      success: true,
      data: {
        summary: {
          responsesInSelectedBranches: totalResponses,
          overallPositiveSentiment:
            overallPositiveSentiment === null ? null : overallPositiveSentiment + '%',
          positiveSentimentGap: sentimentGap === null ? null : sentimentGap + ' pts',
          branchesComparedCount: activeBranches.length,
        },
        aspectScoresByBranch,
        branchesOverview,
        notableDifferences,
      },
    });
  } catch (error) {
    console.error('Error in getBranchComparison:', error);
    res.status(500).json({ success: false, message: 'Server error' });
  }
};
