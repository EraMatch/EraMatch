import { recruiterService } from '../../../../services/recruiter.service';

const stored = (id: unknown) => !!id && !String(id).startsWith('assessment-');

// a group has one assessment: update it when there is one, else create it
export async function saveGroupAssessment(assessment: any, positionId: string, groupId: string, existing: any[]) {
    const payload = {
        position_id: positionId,
        group_id: groupId,
        title: assessment.config.title,
        description: assessment.config.description,
        duration_minutes: assessment.config.duration,
        passing_score: assessment.config.passingScore,
        difficulty_level: assessment.config.difficulty,
        randomizeQuestions: assessment.config.randomizeQuestions,
        proctoring: assessment.config.proctoring,
        showResults: assessment.config.showResults,
        allowReview: assessment.config.allowReview,
        sections: assessment.sections,
    };
    const known: string | undefined = stored(assessment.id) ? assessment.id : existing.find((a) => stored(a?.id))?.id;
    if (known) {
        await recruiterService.updateAssessment(known, payload);
        return { id: known, updated: true };
    }
    try {
        const response = await recruiterService.saveAssessment(payload);
        return { id: (response.assessment_id || `assessment-${Date.now()}`) as string, updated: false };
    } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        const other = message.includes('Only one assessment can be created for this group')
            && message.match(/Existing ID: ([\w-]+)/)?.[1];
        if (!other) throw error;
        await recruiterService.updateAssessment(other, payload);
        return { id: other, updated: true };
    }
}
